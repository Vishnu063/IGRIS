"""One explicit Mac installation followed by verified, foreground-only launches."""
import http.client
import json
import re
from pathlib import Path
import subprocess
import sys
import threading
from mac_package import ROOT, Blocked, native_gate, vm_command
from mac_vm import inspect_instance
from mac_vm_policy import inspect_policy

HOME = Path.home() / 'Library/Application Support/IGRIS'
URL = 'http://127.0.0.1:8765'
# Return only install milestones. No credentials, transcripts or environment.
PROBE = """
from pathlib import Path
import json, subprocess
p=Path.home()/'IGRIS'
if p.is_symlink(): raise SystemExit(2)
if not p.exists():
    print('{}')
else:
    def git(*args):
        return subprocess.check_output(['git','-C',str(p),*args],text=True).strip()
    if git('status','--porcelain'): raise SystemExit(2)
    r=p/'runtime'
    print(json.dumps(dict(commit=git('rev-parse','HEAD'),
        partial=(r/'arm64').exists(), prepared=(r/'arm64/profile.json').is_file(),
        accounts=(r/'mission-control/accounts.json').is_file(),
        tools=(r/'guardian-demo/tools.json').is_file(),
        receipt=(r/'arm64/acceptance.json').is_file())))
"""


def step(action, *args):
    print('IGRIS • '+action.replace('-', ' '), flush=True)
    cmd = [sys.executable, 'scripts/mac_package.py',action,'--allow-changes',*args]
    if subprocess.run(cmd, cwd=ROOT).returncode:
        raise Blocked(f'{action} did not complete. Existing files are preserved. Review the message above.')


# Only clean, detached guest revisions with a known interrupted installation.
TERMINAL_REVISION = '44e84fb0e8d0af90540319c1d71e47e01ad38cf5'
CHAT_REVISION = '3f7ea1eab399a255bd685e9d3cc7d76de3c5f7ca'
REGRESSION_REVISION = 'ce0e7e279c9dfd3679ddd585d1ae51bdb173b2e0'
BUILD_FAILURE_REVISION = '4d2244d7d400bd8c10d85f9412368f75d6f90506'
UPGRADE = """
from pathlib import Path
import subprocess, sys, re
p=Path.home()/'IGRIS'
old,new=sys.argv[1:]
if p.is_symlink() or not all(re.fullmatch('[a-f0-9]{40}',v) for v in (old,new)):
    raise SystemExit(2)
def git(*args):
    return subprocess.check_output(['git','-C',str(p),*args],text=True,timeout=120).strip()
if git('rev-parse','HEAD')!=old or git('rev-parse','--abbrev-ref','HEAD')!='HEAD' or git('status','--porcelain'):
    raise SystemExit('Guest checkout has changed. Nothing overwritten.')
git('fetch','--no-tags','https://github.com/Vishnu063/IGRIS.git',new)
if git('rev-parse','FETCH_HEAD')!=new or git('rev-parse',new+'^')!=old:
    raise SystemExit('Unexpected guest update. Files preserved.')
git('checkout','--detach','--no-overwrite-ignore',new)
"""


def guest_state(binary, env, commit, *, repair=False):
    info = inspect_instance(binary,env,HOME)
    if info['status'] != 'Running':
        raise Blocked('The dedicated VM is not running.')
    raw = subprocess.check_output([binary,'shell','igris','python3','-c',PROBE],
                                  env=env,timeout=30,text=True)
    data = json.loads(raw)
    if data == {}:
        return data
    if (not isinstance(data,dict) or
            set(data) != {'commit','partial','prepared','accounts','tools','receipt'} or
            any(type(v) is not bool for k,v in data.items() if k!='commit')):
        raise Blocked('The guest uses another revision or is unrecognized. Its files have been preserved.')
    interrupted = (data['partial'] and not any(data[k] for k in
                   ('prepared','accounts','tools','receipt')))
    if data['commit'] != commit:
        retry_tests = (data['commit'] in (REGRESSION_REVISION,CHAT_REVISION,TERMINAL_REVISION) and not data['receipt'] and
                       all(data[k] for k in ('partial','prepared','accounts','tools')))
        retry_build = interrupted and data['commit']==BUILD_FAILURE_REVISION
        if not (repair and (retry_tests or retry_build) and
                re.fullmatch('[a-f0-9]{40}',commit)):
            raise Blocked('Unexpected guest revision. Existing installation preserved.')
        print('Updating guest verification and preserving the prepared runtime…' if retry_tests
              else 'Updating the interrupted guest build to the exact Mac checkout…',flush=True)
        subprocess.run([binary,'shell','igris','python3','-c',UPGRADE,
                        data['commit'],commit],env=env,check=True,timeout=180)
        return guest_state(binary,env,commit)
    if (data['partial'] != data['prepared'] and not interrupted) or data['accounts'] != data['tools']:
        raise Blocked('Incomplete guest installation. Review the existing files before continuing.')
    return data


def open_when_ready(done):
    for _ in range(90):
        if done.wait(1):
            return
        conn = http.client.HTTPConnection('127.0.0.1',8765,timeout=1)
        try:
            conn.request('GET','/')
            response = conn.getresponse()
            if response.status == 401 and response.getheader('WWW-Authenticate') == 'Basic realm="IGRIS local owner"':
                if not done.is_set():
                    subprocess.run(['/usr/bin/open', URL],timeout=5)
                return
        except (OSError, http.client.HTTPException, subprocess.SubprocessError):
            pass
        finally:
            conn.close()


def start():
    print('Sign in as owner at '+URL+'. Keep this window open. Press Ctrl+C to stop.')
    print('Your password is the first value under owner in the private file',HOME/'dashboard-accounts.json')
    print('Never share that file or paste it into chat.',flush=True)
    done = threading.Event()
    thread = threading.Thread(target=open_when_ready,args=(done,),daemon=True)
    thread.start()
    try:
        step('start','--specialists')
    finally:
        done.set()
        thread.join(2)


def main():
    native_gate()
    if not (ROOT/'.git').exists():
        raise Blocked('Use the Git checkout command in the README so the VM can verify the exact revision.')
    if subprocess.check_output(['git','status','--porcelain'],cwd=ROOT).strip():
        raise Blocked('This checkout has edits. Keep them and use a clean checkout for Easy Start.')
    commit = subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
    credentials = HOME/'dashboard-accounts.json'
    if credentials.is_symlink():
        raise Blocked('Unrecognized account path. File preserved.')
    existing = (HOME/'vm-state/igris').exists()
    if existing:
        command,env=vm_command(HOME,'stop-vm')
        inspection=inspect_policy(command[0],env,HOME)
        if inspection['policy']!='PASS':
            print(json.dumps(inspection,indent=2))
            if inspection.get('recognized_original_yaml') is not True:
                raise Blocked('Unrecognized forwarding settings. No changes made. See docs/delivery/native-mac-guide.md.')
            print('The original VM policy allows unwanted forwarding. Review the inspection above.')
            print('Migration saves a snapshot, stops only the IGRIS VM and restricts forwarding to local dashboard TCP.')
            if input('Type migrate to apply this change or press Enter to exit: ').strip() != 'migrate':
                return
            step('migrate-vm')
            inspection=inspect_policy(command[0],env,HOME)
            if inspection['policy']!='PASS':
                raise Blocked('Policy migration could not be verified. Setup stopped.')
    if credentials.exists():
        if not existing:
            raise Blocked('Account file exists without its VM. Existing data preserved.')
        return start()

    print('This will complete missing steps for the dedicated IGRIS VM and start local chat.')
    print('Known interrupted guest checkouts will be updated. Existing model files and accounts are reused.')
    print('Downloads may include Lima, Ubuntu, Docker packages and a 1.28 GB model.')
    print('Allow 20 GiB free. The VM uses 4 GiB RAM. Verification may take many minutes.')
    print('Chat history stays in the guest. No paid APIs, microphone or login item.')
    if input('Install and start? Type yes to continue: ').strip().lower() != 'yes':
        return
    if not HOME.exists():
        step('configure')
    if not (HOME/'lima/bin/limactl').is_file() and not existing:
        step('install-lima','--allow-downloads')
    if not existing or inspection['status']=='Stopped':
        step('start-vm')
    command,env=vm_command(HOME,'stop-vm')
    binary=command[0]
    info=guest_state(binary,env,commit,repair=True)
    if not info:
        step('bootstrap-guest','--allow-downloads','--commit',commit)
        info=guest_state(binary,env,commit)
        if not info:
            raise Blocked('Guest installation could not be confirmed.')
    if not info['prepared']:
        step('prepare-runtime','--allow-downloads')
    if not info['accounts']:
        step('create-accounts')
    step('verify-guest')
    step('export-accounts')
    start()


if __name__=='__main__':
    try:
        main()
    except (Blocked, OSError, ValueError, subprocess.SubprocessError) as exc:
        print('IGRIS stopped.',str(exc) if isinstance(exc, Blocked) else
              'Could not verify local setup. Use python3 start.py setup for inspection.',file=sys.stderr)
        raise SystemExit(2)
    except (KeyboardInterrupt, EOFError):
        raise SystemExit('Stopped.')
