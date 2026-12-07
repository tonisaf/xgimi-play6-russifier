"""Build the Play 5 XRM overlay and an independent test helper; never uses ADB."""
import argparse
import hashlib
import json
import secrets
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'russifier'))
from device_profiles import load_manifest


def build(stock, jdk, tools, android_jar, output, signing):
    stock, jdk, tools, android_jar, output, signing = [Path(p).resolve() for p in (stock, jdk, tools, android_jar, output, signing)]
    profile_file = ROOT / 'russifier/profiles/play5.json'
    profile = json.loads(profile_file.read_text(encoding='utf-8'))
    for package, original in profile['originals'].items():
        apk = stock / original['path'].rsplit('/', 1)[-1]
        if hashlib.sha256(apk.read_bytes()).hexdigest() != original['sha256']:
            raise RuntimeError('Неизвестный исходный APK Play 5: ' + package)
    manifest = load_manifest(ROOT / 'russifier', 'play5')
    work = output / 'xrm-overlay'
    work.mkdir(parents=True, exist_ok=True)
    texts = manifest['resourceChecks']['com.xgimi.xrmservice']
    for folder in ('values', 'values-ru', 'values-en', 'values-zh-rCN'):
        resource_dir = work / 'res' / folder
        resource_dir.mkdir(parents=True, exist_ok=True)
        resources = ET.Element('resources')
        for key, text in texts.items():
            ET.SubElement(resources, 'string', {'name': key, 'formatted': 'false'}).text = text
        ET.ElementTree(resources).write(resource_dir / 'strings.xml', encoding='utf-8', xml_declaration=True)
    (work / 'res/xml').mkdir(exist_ok=True)
    mapping = ET.Element('overlay')
    for key in texts:
        ET.SubElement(mapping, 'item', {'target': 'string/' + key, 'value': '@string/' + key})
    ET.ElementTree(mapping).write(work / 'res/xml/overlays.xml', encoding='utf-8', xml_declaration=True)
    (work / 'AndroidManifest.xml').write_text('''<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="com.beam.translation.xrmservice" android:versionCode="2" android:versionName="1.19.53-play5-test1">
<uses-sdk android:minSdkVersion="30" android:targetSdkVersion="30"/>
<application android:hasCode="false" android:label="XGIMI Play 5: перевод XRM"/>
<overlay android:targetPackage="com.xgimi.xrmservice" android:targetName="BeamTranslation" android:resourcesMap="@xml/overlays" android:isStatic="false" android:priority="999"/>
</manifest>''', encoding='utf-8')
    signing.mkdir(parents=True, exist_ok=True)
    password, key = signing / 'password.txt', signing / 'key.p12'
    if not password.exists():
        password.write_text(secrets.token_urlsafe(32), encoding='ascii')
    def run(*args):
        subprocess.run(list(map(str, args)), check=True)
    if not key.exists():
        run(jdk / 'bin/keytool.exe', '-genkeypair', '-keystore', key, '-storepass:file', password,
            '-keypass:file', password, '-alias', 'russifier', '-keyalg', 'RSA', '-keysize', '2048',
            '-validity', '36500', '-dname', 'CN=XGIMI Play 5 Test')
    run(tools / 'aapt2.exe', 'compile', '--dir', work / 'res', '-o', work / 'compiled.zip')
    run(tools / 'aapt2.exe', 'link', '-o', work / 'unsigned.apk', '-I', android_jar,
        '--manifest', work / 'AndroidManifest.xml', '--package-id', '0x80',
        '--no-resource-deduping', '--no-resource-removal', work / 'compiled.zip')
    run(tools / 'zipalign.exe', '-f', '4', work / 'unsigned.apk', work / 'aligned.apk')
    apk = ROOT / 'russifier/payload/xrmservice-play5.apk'
    run(jdk / 'bin/java.exe', '-jar', tools / 'lib/apksigner.jar', 'sign', '--ks', key,
        '--ks-key-alias', 'russifier', '--ks-pass', 'file:' + str(password), '--out', apk, work / 'aligned.apk')
    run(jdk / 'bin/java.exe', '-jar', tools / 'lib/apksigner.jar', 'verify', apk)
    profile['overlayReplacements']['com.xgimi.xrmservice']['sha256'] = hashlib.sha256(apk.read_bytes()).hexdigest()
    profile_file.write_text(json.dumps(profile, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    source = ROOT / 'investigation/bound-startup-2026-10-08'
    bundle = output / 'boot-helper'
    run(sys.executable, source / 'generate_restore.py', '--model', 'play5', '--output', bundle)
    app_manifest = bundle / 'app/AndroidManifest.xml'
    app_manifest.write_text(app_manifest.read_text(encoding='utf-8').replace('versionName="1.19.53"', 'versionName="1.19.53-play5-test1"'), encoding='utf-8')
    run(sys.executable, source / 'build_app.py', '--bundle', bundle, '--jdk', jdk,
        '--build-tools', tools, '--android-jar', android_jar, '--signing-dir', signing)
    return bundle


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stock', type=Path, required=True)
    parser.add_argument('--jdk', type=Path, required=True)
    parser.add_argument('--build-tools', type=Path, required=True)
    parser.add_argument('--android-jar', type=Path, required=True)
    parser.add_argument('--output', type=Path, default=ROOT / '.local/play5-build')
    parser.add_argument('--signing-dir', type=Path, default=ROOT / '.local/play5-signing')
    args = parser.parse_args()
    print(build(args.stock, args.jdk, args.build_tools, args.android_jar, args.output, args.signing_dir))
