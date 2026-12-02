#!/usr/bin/env python3
"""
strip-private-registry-lockfile-entries.py — remove private-registry entries from
Yarn or pnpm lockfiles before running flatpak-node-generator.

Usage:
    python3 strip-private-registry-lockfile-entries.py <input-lockfile> <output-lockfile>

Background
----------
The ProtonMail/WebClients monorepo lockfile contains packages published only
to Proton's private npm registries:

    @proton-meet/*   → https://nexus.protontech.ch/repository/meet-npm/
    @proton/proton-foundation-search
                     → https://nexus.protontech.ch/repository/foundation-npm/
    @proton-docs/*   → unavailable from the public npm registry (HTTP 404)
    @tpe/*           → https://gitlab.protontech.ch/.../packages/npm/
    @protontech/mail-html-to-text-fast-wasm
                     → unavailable from the public npm registry (HTTP 404)

These packages are NOT needed by the applications/pass-desktop or
applications/pass workspaces.  flatpak-node-generator would try to resolve
them from the public npm registry and fail with HTTP 404 errors.

For Yarn 4 lockfiles, the script removes top-level private package stanzas.
For pnpm lockfiles, it removes private package records, matching snapshots, and
references from importer dependency sections. This keeps the sanitized pnpm
lockfile internally consistent while preserving public package entries.

To regenerate generated-sources.json after running this script, pass the
sanitized lockfile to flatpak-node-generator with the matching package manager.
For pnpm v12, use `--pnpm-store-version v11` and install with
`pnpm install --offline --frozen-lockfile --trust-lockfile`.
"""

import re
import sys

import yaml


def _is_private_pnpm_package_name(name: str) -> bool:
    return (
        name.startswith(("@proton-meet/", "@proton-docs/", "@tpe/"))
        or name in (
            "@proton/proton-foundation-search",
            "@protontech/mail-html-to-text-fast-wasm",
        )
    )


def _strip_private_pnpm_lockfile_entries(input_path: str, output_path: str) -> None:
    with open(input_path, encoding="utf-8") as f:
        documents = list(yaml.safe_load_all(f))

    if not documents or not isinstance(documents[-1], dict):
        raise ValueError(f"{input_path}: expected a pnpm lockfile YAML document")

    lockfile = documents[-1]
    packages = lockfile.get("packages")
    if not isinstance(packages, dict):
        raise ValueError(f"{input_path}: missing pnpm packages mapping")

    private_registry_hosts = ("nexus.protontech.ch", "gitlab.protontech.ch")
    private_packages = []
    private_package_names = set()
    for key, info in packages.items():
        if not isinstance(info, dict):
            continue

        package_key = key.lstrip("/")
        match = re.match(r"^(@[^/]+/[^@]+|[^@]+)@", package_key)
        package_name = match.group(1) if match else ""
        resolution = str(info.get("resolution", {})).lower()
        is_private = _is_private_pnpm_package_name(package_name) or any(
            host in resolution for host in private_registry_hosts
        )
        if is_private:
            private_packages.append(key)
            private_package_names.add(package_name)

    for key in private_packages:
        del packages[key]

    snapshots = lockfile.get("snapshots")
    if isinstance(snapshots, dict):
        for key in list(snapshots):
            match = re.match(r"^(@[^/]+/[^@]+|[^@]+)@", key.lstrip("/"))
            package_name = match.group(1) if match else ""
            if package_name in private_package_names or _is_private_pnpm_package_name(
                package_name
            ):
                del snapshots[key]

    importers = lockfile.get("importers")
    if isinstance(importers, dict):
        for importer in importers.values():
            if not isinstance(importer, dict):
                continue
            for section in (
                "dependencies",
                "devDependencies",
                "optionalDependencies",
                "peerDependencies",
            ):
                dependencies = importer.get(section)
                if not isinstance(dependencies, dict):
                    continue
                for package_name in list(dependencies):
                    if (
                        package_name in private_package_names
                        or _is_private_pnpm_package_name(package_name)
                    ):
                        del dependencies[package_name]

    if private_packages:
        print(f"Removing {len(private_packages)} private package(s):")
        for key in private_packages:
            print(f"  {key}")
    else:
        print("No private lockfile entries found — writing unchanged lockfile.")

    with open(output_path, "w", encoding="utf-8") as f:
        yaml.safe_dump_all(documents, f, sort_keys=False)

    print(f"Written to: {output_path}")


def strip_private_lockfile_entries(input_path: str, output_path: str) -> None:
    if input_path.lower().endswith((".yaml", ".yml")):
        _strip_private_pnpm_lockfile_entries(input_path, output_path)
        return

    with open(input_path, encoding="utf-8") as f:
        lines = f.readlines()

    ranges_to_remove: list[tuple[int, int]] = []  # (start, end) exclusive

    i = 0
    while i < len(lines):
        line = lines[i]

        # Top-level stanza headers start with a double-quote in column 0.
        if not line.startswith('"'):
            i += 1
            continue

        header = line.strip()
        stanza_start = i
        i += 1

        # Collect the stanza body (indented lines + blank lines).
        while i < len(lines) and (lines[i].startswith(" ") or lines[i].strip() == ""):
            i += 1
        stanza_end = i  # exclusive

        stanza = "".join(lines[stanza_start:stanza_end])

        # Skip workspace packages (linkType: soft).
        if "linkType: soft" in stanza:
            continue

        # Classify as private if any of the following criteria match:
        is_private = (
            # @proton-meet/* scope with npm: protocol
            (re.match(r'^"@proton-meet/', header) and "npm:" in header)
            # @proton-docs/* scope with npm: protocol
            or (re.match(r'^"@proton-docs/', header) and "npm:" in header)
            # @tpe/* scope with npm: protocol
            or (re.match(r'^"@tpe/', header) and "npm:" in header)
            # Package resolved from a Proton private archive URL
            or "__archiveUrl" in stanza
            # Known private packages with otherwise public-looking lockfile resolutions
            or re.match(r'^"@proton/proton-foundation-search@', header)
            or re.match(r'^"@protontech/mail-html-to-text-fast-wasm@', header)
        )

        if is_private:
            ranges_to_remove.append((stanza_start, stanza_end))

    if not ranges_to_remove:
        print("No private lockfile entries found — writing unchanged lockfile.")
    else:
        print(f"Removing {len(ranges_to_remove)} private stanza(s):")
        for s, e in ranges_to_remove:
            print(f"  lines {s + 1}–{e}: {lines[s].strip()[:70]}")

    remove_indices: set[int] = set()
    for s, e in ranges_to_remove:
        remove_indices.update(range(s, e))

    new_lines = [l for idx, l in enumerate(lines) if idx not in remove_indices]

    with open(output_path, "w", encoding="utf-8") as f:
        f.writelines(new_lines)

    print(
        f"Done: {len(lines)} lines → {len(new_lines)} lines "
        f"(removed {len(lines) - len(new_lines)})."
    )
    print(f"Written to: {output_path}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(f"Usage: {sys.argv[0]} <input-yarn.lock> <output-yarn.lock>")
    strip_private_lockfile_entries(sys.argv[1], sys.argv[2])
