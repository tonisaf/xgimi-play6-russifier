"""Exercise the shipped update entry point in an isolated extracted ZIP, without ADB."""
from pathlib import Path
import subprocess,sys,tempfile,zipfile

def check(archive):
    with tempfile.TemporaryDirectory(prefix='xgimi-portable-') as directory:
        root=Path(directory)
        with zipfile.ZipFile(archive) as source:source.extractall(root)
        kit=next(root.glob('*/kit'))
        code='''
import os,sys,runpy
from pathlib import Path
from unittest.mock import patch
kit=Path(sys.argv[1]);model=sys.argv[2];os.environ['XGIMI_RUSSIFIER_MODEL']=model;sys.path.insert(0,str(kit))
import boot_update,boot_common,remote_setup
from installer import MANIFEST
from device_profiles import boot_bundle
import hashlib
assert MANIFEST.get('model','play6')==model
for name,digest in MANIFEST['files'].items():
    assert hashlib.sha256((kit/'payload'/name).read_bytes()).hexdigest()==digest,name
calls=[]
def validate_update(installer,bundle):
    assert Path(bundle)==boot_bundle(kit,MANIFEST),bundle
    info,sources,helper=boot_common.validate_bundle(bundle,kit/'payload')
    assert helper.is_file() and sources
    calls.append(info['directory'])
sys.argv=[str(kit/'launch.py'),'update-boot','--model',model,'--device','127.0.0.1:5555']
with patch.object(boot_update,'Installer') as updater,patch.object(boot_update,'update',validate_update):
    updater.return_value.serial='127.0.0.1:5555';updater.return_value.command.return_value.stdout='device'
    try:runpy.run_path(str(kit/'launch.py'),run_name='__main__')
    except SystemExit as exc:assert exc.code==0,exc.code
assert len(calls)==1
module,apk=remote_setup.validate_module(kit)
assert apk.is_file() and module['versionCode'] > 0
def validate_remote(installer):
    remote_setup.validate_module(kit)
    calls.append('remote')
sys.argv=[str(kit/'launch.py'),'install-remote','--model',model,'--device','127.0.0.1:5555']
with patch.object(remote_setup,'Installer') as fake,patch.object(remote_setup,'install',validate_remote):
    fake.return_value.logs=kit/'runs/test'
    try:runpy.run_path(str(kit/'launch.py'),run_name='__main__')
    except SystemExit as exc:assert exc.code==0,exc.code
assert calls[-1]=='remote'
print('Portable update/remote entry points and all bundle hashes verified:',model)
'''
        models=['play6','play5'] if (kit/'profiles/play5.json').is_file() else ['play6']
        for model in models:
            subprocess.run([str(kit/'runtime/python.exe'),'-I','-c',code,str(kit),model],cwd=root,check=True)

if __name__=='__main__':check(Path(sys.argv[1]).resolve())
