#!/usr/bin/env python3
"""Build a Bluetooth-only experimental.10 snapshot with its tested HCI rollback."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import plistlib
import shutil
import subprocess
import tarfile
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
RELEASE = 'WCN7850-bt-exp10-20261129'
NEW_BUNDLE = 'IntelBTPatcher-1.1.0-experimental.10.kext'
OLD_BUNDLE = 'rollback/IntelBTPatcher-1.1.0-experimental.6.kext'
ROLLBACK_SHA = '1ef69ff93da69a833ec9911f34d8d405152dfed33bf6eb051fddc1d57ff39fcb'


def output(*arguments):
    return subprocess.check_output(arguments, cwd=REPO, text=True).strip()


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sources():
    result = subprocess.check_output(['git', 'ls-files', '-z', '--cached', '--others',
                                      '--exclude-standard', '--', 'bluetooth', 'LICENSES.md'], cwd=REPO)
    paths = sorted(set(name.decode() for name in result.split(b'\0') if name))
    fingerprints = {}
    for relative in paths:
        path = REPO/relative
        if path.is_symlink():
            raise SystemExit(f'Source symlink is not supported: {relative}')
        if path.is_file():
            fingerprints[relative] = digest(path)
    return fingerprints


def review_patch(base):
    patch = subprocess.check_output(['git', 'diff', '--binary', base, '--', 'bluetooth'], cwd=REPO)
    result = subprocess.check_output(['git', 'ls-files', '-z', '--others', '--exclude-standard',
                                      '--', 'bluetooth'], cwd=REPO)
    for name in sorted(name.decode() for name in result.split(b'\0') if name):
        diff = subprocess.run(['git', 'diff', '--no-index', '--binary', '--', '/dev/null', name],
                              cwd=REPO, capture_output=True, check=False)
        if diff.returncode not in (0, 1):
            raise SystemExit(f'Could not create review patch for {name}')
        patch += diff.stdout
    return patch


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rollback-bundle', type=Path, required=True)
    parser.add_argument('--output', type=Path, default=ROOT/'build'/RELEASE)
    args = parser.parse_args()
    rollback = args.rollback_bundle.resolve()
    target = args.output.resolve()
    zip_path = target.with_suffix('.zip')
    if target.exists() or zip_path.exists():
        raise SystemExit('Refusing to overwrite an existing versioned package')
    old_executable = rollback/'Contents/MacOS/IntelBTPatcher'
    if digest(old_executable) != ROLLBACK_SHA:
        raise SystemExit('Rollback is not the sealed experimental.6 executable')
    base = output('git', 'rev-parse', 'HEAD')
    fingerprints = sources()
    patch = review_patch(base)
    private_home = str(Path.home()).encode()
    if private_home in patch:
        raise SystemExit('Review patch contains the build-machine home path')
    subprocess.run(['bash', 'scripts/build-intelbtpatcher.sh'], cwd=ROOT, check=True)
    if fingerprints != sources() or patch != review_patch(base):
        raise SystemExit('Bluetooth sources changed during the build; package was not created')
    bundle = ROOT/'build/IntelBTPatcher.kext'
    executable = bundle/'Contents/MacOS/IntelBTPatcher'
    binary = executable.read_bytes()
    if b'1.1.0-experimental.10' not in binary or private_home in binary:
        raise SystemExit('Missing revision or private build paths in the new executable')
    if output('xcrun', 'lipo', '-archs', str(executable)) != 'x86_64':
        raise SystemExit('Expected an x86_64 executable')
    if output('xcrun', 'nm', '-uj', str(executable)) != output('xcrun', 'nm', '-uj', str(old_executable)):
        raise SystemExit('New imports differ from the tested baseline')
    info = plistlib.loads((bundle/'Contents/Info.plist').read_bytes())
    if info['CFBundleExecutable'] != 'IntelBTPatcher':
        raise SystemExit('Unexpected bundle executable')
    source_digest = hashlib.sha256(json.dumps(fingerprints, sort_keys=True,
                                             separators=(',', ':')).encode()).hexdigest()
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='qca-exp10-package-', dir=target.parent) as temporary:
        stage = Path(temporary)/RELEASE
        stage.mkdir()
        shutil.copytree(bundle, stage/NEW_BUNDLE)
        shutil.copytree(rollback, stage/OLD_BUNDLE)
        shutil.copy2(ROOT/'tools/install-exp10.sh', stage/'install.sh')
        shutil.copy2(ROOT/'docs/experimental-10-advertising.md', stage/'CHANGES.md')
        shutil.copy2(ROOT/'docs/CLAUDE-HANDOFF-experimental-10.md', stage/'CLAUDE-HANDOFF.md')
        (stage/'source-files.json').write_text(json.dumps(fingerprints, indent=2, sort_keys=True)+'\n')
        (stage/'experimental-10.patch').write_bytes(patch)
        with tarfile.open(stage/'source.tar.gz', 'w:gz') as archive:
            for relative in fingerprints:
                path = REPO/relative
                data = path.read_bytes()
                if hashlib.sha256(data).hexdigest() != fingerprints[relative]:
                    raise SystemExit('Bluetooth sources changed while archiving')
                entry = tarfile.TarInfo(relative)
                entry.mode = 0o755 if path.stat().st_mode & 0o111 else 0o644
                entry.size = len(data)
                archive.addfile(entry, io.BytesIO(data))
        manifest = dict(release=RELEASE, source_base=base, source_tree_sha256=source_digest,
                        source_contains_uncommitted_changes=bool(patch), hardware_verified=False,
                        changed_bundles=['IntelBTPatcher'], target_builds=['25G342'],
                        dependencies=json.loads((ROOT/'dependencies.lock.json').read_text()),
                        rollback_executable_sha256=ROLLBACK_SHA,
                        new_executable_sha256=digest(executable),
                        bundle_version=info['CFBundleVersion'])
        (stage/'manifest.json').write_text(json.dumps(manifest, indent=2)+'\n')
        (stage/'README.md').write_text('''# Bluetooth experimental.10 test package

Only IntelBTPatcher changes. Keep the installed BlueToolFixup experimental.9,
BluetoothWCN7850 and Wi-Fi kexts. No new boot argument is required for the
address retry. The duplicate-filter comparison stays off by default.

On the target, from this directory:

```sh
shasum -a 256 -c SHA256SUMS
bash install.sh && sudo reboot
```

Check paired devices, AirDrop to the iPhone before receiving anything, Instant
Hotspot, Handoff and sleep/wake with the LE mouse connected. Follow CHANGES.md.

The new retry has an off switch: -qcaadvretryoff. To compare discovery later,
add -qcanodupfilter locally and reboot; remove it or use -qcadupfilteroff to
stop the comparison. The installer does not edit boot arguments or config.

Rollback only IntelBTPatcher to the sealed experimental.6 build:

```sh
bash install.sh --rollback && sudo reboot
```

Both operations verify the package, check EFI space and save a verified copy
of the previous bundle under backups on the main disk before swapping it.
Hardware testing is pending. No install, reboot, commit or publication is
performed by the packager. The snapshot and patch include Bluetooth only;
source-files.json identifies the exact uncommitted source contents.
''')
        checksum_lines = []
        for relative in (NEW_BUNDLE, OLD_BUNDLE):
            file = Path(relative)/'Contents/MacOS/IntelBTPatcher'
            checksum_lines.append(hashlib.md5((stage/file).read_bytes()).hexdigest()+'  '+str(file)+'\n')
        (stage/'MD5SUMS').write_text(''.join(checksum_lines))
        files = sorted(path for path in stage.rglob('*') if path.is_file())
        (stage/'SHA256SUMS').write_text(''.join(digest(path)+'  '+str(path.relative_to(stage))+'\n' for path in files))
        if fingerprints != sources() or patch != review_patch(base):
            raise SystemExit('Bluetooth sources changed before sealing the package')
        stage.rename(target)
    with zipfile.ZipFile(zip_path, 'x', zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(target.rglob('*')):
            if path.is_file():
                archive.write(path, path.relative_to(target.parent))
    zip_path.with_suffix('.zip.sha256').write_text(digest(zip_path)+'  '+zip_path.name+'\n')
    print(f'Package {target.name}; source base {base}; source digest {source_digest}')
    print(f'New executable SHA-256 {digest(executable)}')


if __name__ == '__main__':
    main()
