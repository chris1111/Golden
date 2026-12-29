"""Golden asks for the Mac password once, at the start, and every sudo after it (HAO's too) gets it by itself.
The password is never written to the disk: it stays in this program's memory, and sudo's helper reads it through a pipe
in a folder only this user can open. The folder is removed when Golden stops."""
import atexit
import getpass
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

SUDO = '/usr/bin/sudo'


class Stop(Exception):
    pass


def typed():
    """One password, from the app's window or typed in the Terminal. None: canceled."""
    window = os.environ.get('SUDO_ASKPASS')
    if window and not sys.stdin.isatty():
        done = subprocess.run([window], capture_output=True, text=True)
        return None if done.returncode else done.stdout.rstrip('\n')
    try:
        return getpass.getpass('Your Mac password (asked once): ')
    except EOFError:
        return None


def right(password):
    subprocess.run([SUDO, '-k'], capture_output=True)          # a password typed a moment ago must not count
    return subprocess.run([SUDO, '-S', '-p', '', '-v'], input=password + '\n', capture_output=True,
                          text=True).returncode == 0


def give(pipe, password):
    while True:
        try:
            with open(pipe, 'w') as out:                       # waits until sudo's helper reads
                out.write(password + '\n')
        except BrokenPipeError:
            pass
        except OSError:
            return
        time.sleep(0.2)


def serve(password):
    """From now on, 'sudo' of this program and of those it starts reads the password by itself."""
    folder = Path(tempfile.mkdtemp(prefix='golden-sudo-'))     # only this user can open it
    atexit.register(shutil.rmtree, folder, ignore_errors=True)
    pipe, helper, sudo = folder / 'pipe', folder / 'askpass', folder / 'sudo'
    os.mkfifo(pipe, 0o600)
    helper.write_text('#!/bin/sh\nexec head -n 1 "%s"\n' % pipe)
    sudo.write_text('#!/bin/sh\nfor a in "$@"; do [ "$a" = -n ] && exec %s "$@"; done\nexec %s -A "$@"\n' % (SUDO, SUDO))
    helper.chmod(0o700)
    sudo.chmod(0o700)
    threading.Thread(target=give, args=(pipe, password), daemon=True).start()
    os.environ['SUDO_ASKPASS'] = str(helper)
    os.environ['PATH'] = '%s:%s' % (folder, os.environ['PATH'])
    os.environ['GOLDEN_SUDO'] = str(folder)


def ask():
    """Asks once; a second call, here or in a program started from here, does nothing."""
    folder = os.environ.get('GOLDEN_SUDO')
    if folder and Path(folder, 'sudo').is_file():
        return
    for _ in range(3):
        password = typed()
        if password is None:
            raise Stop('No password: nothing was done.')
        if right(password):
            serve(password)
            return
        print('That password is not right.', flush=True)
    raise Stop('The password was not accepted: nothing was done.')
