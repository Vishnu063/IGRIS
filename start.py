"""IGRIS local launcher. No background service, automatic installs or paid APIs."""
import argparse
import os
import platform
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'src'))
CONTROL = Path.home() / 'Library/Application Support/IGRIS'
MAC_GUIDE = 'docs/delivery/native-mac-guide.md'
LANGUAGES = {'en': 'English', 'hi': 'हिन्दी', 'mr': 'मराठी'}


def run(*args):
    env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'))
    return subprocess.run([sys.executable, *args], cwd=ROOT, env=env).returncode


def mac():
    return platform.system() == 'Darwin' and platform.machine() == 'arm64'


def linux_ops():
    return platform.system() == 'Linux' and platform.machine() == 'x86_64'


def accounts():
    if mac():
        return CONTROL / 'dashboard-accounts.json'
    return ROOT / 'runtime/mission-control/accounts.json'


def roles():
    from igris.specialists.live import LiveSpecialists
    service = LiveSpecialists()
    choices = service.choices()
    for choice in choices:
        service.arguments(choice['role'], 'Review the selected task.')
    return choices


def status():
    print('IGRIS  |  ' + platform.system() + ' ' + platform.machine())
    print(f"Specialists   {len(roles())} verified role definitions. Advice requires Hermes and approval.")
    if mac():
        print('Chat          ' + ('Account file found. Start checks guest acceptance.' if accounts().is_file()
                                  else 'Choose Setup to inspect the private VM and finish preparation.'))
        print('Voice         ' + ('Run Voices to check installed languages.' if (ROOT/'runtime/native-voice/build.json').is_file()
                                  else 'Build the local voice helper in Setup. Text entry works without it.'))
    else:
        print('Chat          ' + ('Runtime folder found. Launch checks file integrity and Docker.'
                                  if (ROOT/'runtime/hermes-venv').is_dir() else
                                  'Hermes needs preparation. See integrations/hermes-inference/README.md.'))
        print('Voice         English, Hindi and Marathi voice require an Apple Silicon Mac.')
    if linux_ops():
        missing = []
        if not shutil.which('docker') or not Path('/var/run/docker.sock').is_socket():
            missing.append('local Docker')
        if not all((ROOT/'runtime/ops'/name).exists() for name in ('docker','ops-pilot','triage')):
            missing.append('pinned Ops Pilot components')
        print('Ops Pilot     ' + ('Missing ' + ' and '.join(missing) if missing else 'Files found. Each probe needs approval.'))
    else:
        print('Ops Pilot     Use the reviewed Linux x86-64 connector. No remote Docker access.')
    print('Dashboard     http://127.0.0.1:8765 while running')


def choose(items):
    for i, (label, _) in enumerate(items, 1):
        print(f'  {i}. {label}')
    selected = input('Choose a number or press Enter to exit: ').strip()
    if not selected:
        return None
    if selected not in {str(i) for i in range(1, len(items)+1)}:
        raise SystemExit('Choose one of the listed numbers.')
    return items[int(selected)-1][1]


def setup():
    if not mac():
        print('Linux chat setup: integrations/hermes-inference/README.md')
        print('Docker monitoring: docs/integrations/ops-lifecycle.md')
        if not linux_ops():
            return 2
        action = choose([('Check Hermes files, image and Docker limits', 'check'),
                         ('Download pinned Ops Pilot source and check the Docker client', 'ops')])
        if action == 'ops':
            if not shutil.which('docker'):
                print('Install the reviewed Docker client before preparing Ops Pilot.')
                return 2
            return run('scripts/prepare_ops_runtime.py', '--prepare')
        return check_runtime() if action else 0
    print('Choose only the next step for this Mac. Existing installs should start with inspection.')
    print('Review the inspection before migration. See ' + MAC_GUIDE)
    steps = [
        ('Inspect existing VM without starting it', 'inspect-vm'),
        ('Configure a NEW private installation', 'configure'),
        ('Download and install private Lima', 'install-lima'),
        ('Migrate a reviewed legacy VM policy and stop the dedicated VM', 'migrate-vm'),
        ('Start the dedicated VM (first boot may download Ubuntu)', 'start-vm'),
        ('Download guest packages and clone this exact Git commit into a new guest', 'bootstrap-guest'),
        ('Download and prepare Hermes and the local model in the guest', 'prepare-runtime'),
        ('Create private guest accounts and a restricted demo workspace once', 'create-accounts'),
        ('Verify the guest with live local inference and tests', 'verify-guest'),
        ('Copy private dashboard credentials from guest to Mac once', 'export-accounts'),
        ('Build the on-device voice helper with the installed Swift SDK', 'build'),
        ('Stop the dedicated VM', 'stop-vm')]
    action = choose(steps)
    if not action:
        return 0
    if action == 'inspect-vm':
        return run('scripts/mac_package.py', action)
    if input('Apply this step only? Type yes to proceed: ').strip() != 'yes':
        return 0
    if action == 'build':
        return run('scripts/build_mac_voice.py','--allow-changes')
    extra = []
    if action in ('install-lima','bootstrap-guest','prepare-runtime'):
        extra.append('--allow-downloads')
    if action == 'bootstrap-guest':
        if subprocess.check_output(['git','status','--porcelain'],cwd=ROOT).strip():
            raise SystemExit('Preserve local edits and use a clean reviewed checkout for guest setup.')
        extra.extend(['--commit',subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()])
    return run('scripts/mac_package.py',action,'--allow-changes',*extra)


def check_runtime():
    from igris.adapters.hermes_chat import DockerHermesAdapter, DockerUnavailable, RuntimeAssetsUnavailable
    from igris.adapters.contracts import AdapterUnavailable, ContractError
    try:
        adapter = DockerHermesAdapter()
        adapter._preflight()
        from igris.isolated import docker_command, docker_environment
        subprocess.run(docker_command()+['image','inspect',adapter.profile['container_image']],
                       timeout=10, env=docker_environment(), check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except RuntimeAssetsUnavailable:
        print('Prepare the pinned Hermes files first. See integrations/hermes-inference/README.md.')
    except (DockerUnavailable,subprocess.SubprocessError):
        print('Check the managed Docker daemon, resource limits and exact image.')
    except (AdapterUnavailable, ContractError, OSError, ValueError):
        print('Runtime verification blocked. Review the native profile, files and kernel proof.')
    else:
        print('Hermes prerequisites passed. A real reply still requires inference.')
        return 0
    return 2


def launch(action, language=None, instance=None):
    if action == 'status':
        return 0
    if action == 'roles':
        for item in roles():
            print(item['role'].ljust(22), item['focus'])
        return 0
    if action == 'setup':
        return setup()
    if action in ('voice','voices','text'):
        if action != 'text' and not mac():
            raise SystemExit('Native speech requires Apple Silicon macOS. Use text with a running dashboard.')
        if action == 'voices':
            return run('-m','igris.voice.native','--capabilities')
        if not accounts().is_file():
            raise SystemExit('Start the dashboard and finish private account setup first.')
        if language is None:
            language = choose([(name, code) for code,name in LANGUAGES.items()])
        if not language:
            return 0
        mode = ['--text'] if action == 'text' else ['--record','5','--allow-microphone','--speak','--play']
        return run('-m','igris.voice.native','--accounts-file',str(accounts()),'--language',language,*mode)
    if action == 'ops' and not linux_ops():
        raise SystemExit('Ops Pilot needs its Linux x86-64 host. See docs/integrations/ops-lifecycle.md.')
    if action == 'ops':
        print('Read-only Ops Pilot. Each probe requires your approval.',flush=True)
    else:
        print('Local chat with private history. Each specialist request needs your approval.',flush=True)
    if mac():
        if not accounts().is_file():
            raise SystemExit('Choose Setup to verify the guest and export private accounts first.')
        print('Sign in as owner using the private file at', accounts(),flush=True)
        return run('scripts/mac_package.py','start','--allow-changes','--specialists')
    if not linux_ops():
        raise SystemExit('Use a prepared Linux x86-64 host or the native Mac launcher.')
    args = ['-m','igris.mission_control','--remember','--accounts-file',str(accounts())]
    if action == 'ops':
        if not Path('/var/run/docker.sock').is_socket() or not shutil.which('docker'):
            raise SystemExit('Start the managed Docker daemon on the Linux host first.')
        if not all((ROOT/'runtime/ops'/name).exists() for name in ('docker','ops-pilot','triage')):
            raise SystemExit('Choose Setup to prepare pinned Ops Pilot components first.')
        if instance is None:
            args.append('--ops-demo')
        else:
            from igris.memory import private_file
            from igris.guardian.policy import Denied
            try:
                config = private_file(instance)
            except (OSError, Denied):
                raise SystemExit('Use a private configuration for an authorized disposable target.')
            args.extend(['--ops-instance',str(config)])
        args.extend(['--ops-mode','on_demand'])
    else:
        if check_runtime():
            return 2
        args.append('--enable-specialists')
    if not accounts().exists():
        rc = run('scripts/create_dashboard_accounts.py','--output',str(accounts()))
        if rc:
            return rc
    print('Sign in as owner using the private file at',accounts(),flush=True)
    return run(*args)


def main():
    if sys.version_info < (3, 11):
        raise SystemExit('Run IGRIS with Python 3.11 or newer.')
    parser = argparse.ArgumentParser(description=__doc__)
    actions = [('Start chat and specialists with private history','start'),('View all specialist roles','roles'),
               ('Type a question in a running dashboard','text'),('Check installed Mac voices','voices'),
               ('Speak for five seconds and play the reply','voice'),
               ('Open an on-demand Ops Pilot demo with a disposable Docker app','ops'),
               ('Setup and diagnostics','setup')]
    parser.add_argument('action',nargs='?',choices=['status']+[key for _,key in actions])
    parser.add_argument('language',nargs='?',choices=list(LANGUAGES))
    parser.add_argument('--instance',type=Path,help='Private configuration for an authorized disposable Ops target')
    args = parser.parse_args()
    if args.instance and args.action != 'ops':
        parser.error('--instance requires ops')
    if args.language and args.action not in ('voice','text'):
        parser.error('Choose a language with voice or text.')
    status()
    selected = args.action or choose(actions)
    return launch(selected,args.language,args.instance) if selected else 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (EOFError, KeyboardInterrupt):
        raise SystemExit('Cancelled.')
    except (OSError, subprocess.SubprocessError) as exc:
        raise SystemExit('Setup unavailable ('+type(exc).__name__+'). Check the local prerequisites.')
