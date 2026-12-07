"""Select a checksum-gated model profile before importing installer modules."""
import argparse
import json
from pathlib import Path

MODELS = ('play6', 'play5')


def load_manifest(base, model='play6'):
    if model not in MODELS:
        raise ValueError('Неизвестная модель: ' + model)
    base = Path(base)
    manifest = json.loads((base / 'manifest.json').read_text(encoding='utf-8'))
    if model == 'play6':
        return manifest
    profile = json.loads((base / 'profiles' / (model + '.json')).read_text(encoding='utf-8'))
    for key in ('fingerprint', 'product', 'device', 'sdk'):
        manifest[key] = profile[key]
    manifest.update(model=model, displayName=profile['displayName'], experimental=True)
    manifest['originals'].update(profile['originals'])
    for package in profile['excludePackages']:
        manifest['originals'].pop(package, None)
        for section in ('resourceChecks', 'arrayChecks'):
            manifest.get(section, {}).pop(package, None)
        for section in ('overlays', 'runtimePatches'):
            removed = [item for item in manifest.get(section, []) if item['target'] == package]
            for item in removed:
                manifest['files'].pop(item['file'], None)
            manifest[section] = [item for item in manifest.get(section, []) if item['target'] != package]
    for package, keys in profile['excludeStrings'].items():
        for key in keys:
            manifest['resourceChecks'][package].pop(key)
    for package, replacement in profile['overlayReplacements'].items():
        items = [item for item in manifest['overlays'] if item['target'] == package]
        if len(items) != 1:
            raise ValueError('Неоднозначная замена оверлея: ' + package)
        item = items[0]
        manifest['files'].pop(item['file'])
        item['file'] = replacement['file']
        manifest['files'][item['file']] = replacement['sha256']
    return manifest


def runs_dir(base, manifest):
    root = Path(base) / 'runs'
    return root / 'play5' if manifest.get('model') == 'play5' else root


def boot_bundle(base, manifest):
    root = Path(base) / 'boot-helper'
    return root / 'play5' if manifest.get('model') == 'play5' else root


def configure(argv):
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument('--model', choices=MODELS, default='play6')
    args, remaining = parser.parse_known_args(argv)
    return args.model, remaining
