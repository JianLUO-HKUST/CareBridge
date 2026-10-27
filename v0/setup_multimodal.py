"""Explicit local setup; downloads libraries/models, never care materials."""
import argparse
import hashlib
import subprocess
import sys
from pathlib import Path
import manage


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--check',action='store_true');parser.add_argument('--models-only',action='store_true');args=parser.parse_args()
    config=manage.read_json(manage.V0/'config/multimodal.json')
    python=manage.workspace_path(config['worker_python']);model=manage.workspace_path(config['whisper_model'])
    manifest=manage.read_json(manage.V0/'config/whisper-base.manifest.json')
    if not args.check and not args.models_only:
        if not python.exists():subprocess.run([sys.executable,'-m','venv','--without-pip',str(python.parents[1])],check=True)
        subprocess.run([sys.executable,'-m','pip','--python',str(python),'install','-r',str(manage.V0/'config/multimodal-requirements.lock.txt')],check=True)
    if not args.check:model.mkdir(parents=True,exist_ok=True)
    for entry in manifest['files']:
        path=model/entry['path']
        if path.exists() and path.stat().st_size==entry['bytes'] and sha(path)==entry['sha256']:continue
        if args.check:raise RuntimeError('模型缺失或校验未通过：'+entry['path'])
        partial=path.with_suffix(path.suffix+'.part')
        url=manifest['repository']+'/resolve/'+manifest['commit']+'/'+entry['path']
        subprocess.run(['curl.exe','--fail','--location','--retry','2','--connect-timeout','20','--max-time','600','--output',str(partial),url],check=True)
        if partial.stat().st_size!=entry['bytes'] or sha(partial)!=entry['sha256']:raise RuntimeError('下载模型校验失败，未启用：'+entry['path'])
        partial.replace(path)
    subprocess.run([str(python),'-c','import faster_whisper,rapidocr_onnxruntime,av; print("Local recognition libraries ready")'],check=True)
    print('本地中文OCR和语音模型已核验；原音原图不上传模型服务。')


if __name__=='__main__':main()
