#!/usr/bin/env python3
"""Arbeitsordner von CANtrix: Ordnerstruktur anlegen und die mitgelieferten Beispiele hineinkopieren.

Der Arbeitsordner selbst kommt aus ``workspace_dir()`` in ``CAN_Common.py`` (aus den Quellen der Projektordner,
im Programm Dokumente/CANtrix). Im Programm liegen die Beispiele schreibgeschützt im Ordner ``Beispiele`` der
mitgelieferten Daten; ``prepare_workspace`` kopiert sie beim Start in den Arbeitsordner. Vorhandene Dateien werden
nie überschrieben, und eine Datei, die schon einmal kopiert wurde (Liste in ``MARKER``), kommt nicht wieder, wenn
der Nutzer sie gelöscht hat. Neue Beispiele einer späteren Version kommen dagegen dazu.

Für die Build-Skripte: ``python3 Sourcen/CAN_Workspace.py --stage <Zielordner>`` legt die versionierten Beispiele
des Projektordners in einen Ordner, den PyInstaller als ``Beispiele`` einbindet.

Nur Standardbibliothek, kompatibel mit Python 3.6.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys

from CAN_Common import is_frozen, resource_dir, workspace_dir

# Ordnerstruktur des Arbeitsordners (wie "Batch/00 - create_folders_…").
FOLDERS = ('Database/Demo', 'Database/TRACE32', 'Database/VectorIO', 'Database/BLE', 'Database/LogicAnalyzer',
           'Database/Shelly', 'Nodes/Demo', 'Panel/Demo', 'Plugins', 'Traces/Demo', 'Traces/LogicAnalyzer')
# Beispiele (Ordner oder Dateien, relativ zum Projektordner bzw. zu ``Beispiele`` im Programm).
EXAMPLES = ('Database/Demo', 'Nodes/Demo', 'Panel/Demo', 'Traces/Demo', 'Plugins/OBD_DTC.py',
            'Demo_config.canconfig')
EXAMPLES_FOLDER = 'Beispiele'  # in den mitgelieferten Daten des Programms
MARKER = '.cantrix-workspace.json'  # im Arbeitsordner: {"examples": [bereits kopierte Dateien]}
SKIPPED_NAMES = ('.DS_Store', 'Thumbs.db', '__pycache__')
SKIPPED_ENDINGS = ('.bak', '.part', '.pyc')


def examples_dir():
    """Ordner mit den Beispielen: im Programm die mitgelieferten, aus den Quellen der Projektordner."""
    if is_frozen():
        return os.path.join(resource_dir(), EXAMPLES_FOLDER)
    return resource_dir()


def _wanted(name):
    return name not in SKIPPED_NAMES and not name.endswith(SKIPPED_ENDINGS)


def example_files(root):
    """Relative Pfade (mit '/') aller Beispieldateien unter root."""
    files = []
    for item in EXAMPLES:
        path = os.path.join(root, item.replace('/', os.sep))
        if os.path.isfile(path):
            if _wanted(os.path.basename(path)):
                files.append(item)
            continue
        for folder, folders, names in os.walk(path):
            folders[:] = sorted(name for name in folders if _wanted(name))
            for name in sorted(names):
                if _wanted(name):
                    files.append(os.path.relpath(os.path.join(folder, name), root).replace(os.sep, '/'))
    return files


def _same_folder(first, second):
    try:
        return os.path.samefile(first, second)
    except OSError:
        return os.path.normcase(os.path.abspath(first)) == os.path.normcase(os.path.abspath(second))


def _read_marker(workspace):
    try:
        with open(os.path.join(workspace, MARKER), encoding='utf-8') as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _write_marker(workspace, copied):
    path = os.path.join(workspace, MARKER)
    with open(path + '.part', 'w', encoding='utf-8') as handle:
        json.dump({'examples': sorted(copied)}, handle, indent=2, ensure_ascii=False)
    os.replace(path + '.part', path)


def copy_examples(workspace, examples, skip=()):
    """Kopiert die Beispiele, die im Arbeitsordner fehlen (außer denen in skip); gibt die kopierten zurück."""
    copied = []
    for relative in example_files(examples):
        target = os.path.join(workspace, relative.replace('/', os.sep))
        if relative in skip or os.path.exists(target):
            continue
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copy2(os.path.join(examples, relative.replace('/', os.sep)), target)
        copied.append(relative)
    return copied


def prepare_workspace(workspace=None, examples=None):
    """Legt den Arbeitsordner mit seiner Ordnerstruktur an und kopiert neue Beispiele hinein.

    Gibt die Liste der kopierten Dateien zurück; wirft OSError, wenn der Ordner nicht beschreibbar ist.
    Liegen die Beispiele schon im Arbeitsordner (Start aus den Quellen), wird nichts kopiert."""
    workspace = workspace or workspace_dir()
    examples = examples or examples_dir()
    for folder in FOLDERS:
        os.makedirs(os.path.join(workspace, folder.replace('/', os.sep)), exist_ok=True)
    if not os.path.isdir(examples) or _same_folder(workspace, examples):
        return []
    marker = _read_marker(workspace)
    known = set(marker.get('examples') or ()) if marker else set()
    copied = copy_examples(workspace, examples, skip=known)
    if marker is None or copied:
        _write_marker(workspace, known.union(copied))
    return copied


def restore_examples(workspace=None, examples=None):
    """Menü "Beispiele wiederherstellen": kopiert alle fehlenden Beispiele, auch früher gelöschte.
    Gibt die kopierten zurück (vorhandene Dateien bleiben unverändert)."""
    workspace = workspace or workspace_dir()
    examples = examples or examples_dir()
    for folder in FOLDERS:
        os.makedirs(os.path.join(workspace, folder.replace('/', os.sep)), exist_ok=True)
    if not os.path.isdir(examples) or _same_folder(workspace, examples):
        return []
    copied = copy_examples(workspace, examples)
    marker = _read_marker(workspace) or {}
    _write_marker(workspace, set(marker.get('examples') or ()).union(example_files(examples)))
    return copied


def tracked_files(project):
    """Versionierte Beispieldateien laut Git, oder None ohne Git bzw. außerhalb eines Repositorys."""
    try:
        output = subprocess.check_output(['git', '-C', project, 'ls-files', '-z', '--'] + list(EXAMPLES),
                                         stderr=subprocess.DEVNULL)
    except (OSError, subprocess.CalledProcessError):
        return None
    return [name for name in output.decode('utf-8').split('\0') if name and _wanted(os.path.basename(name))]


def stage_examples(project, target):
    """Für die Build-Skripte: legt die Beispiele des Projektordners nach target (vorher geleert).
    Nimmt nur versionierte Dateien, damit lokale Traces, .bak-Dateien usw. nicht ins Programm kommen."""
    files = tracked_files(project)
    if files is None:
        files = example_files(project)
    if os.path.isdir(target):
        shutil.rmtree(target)
    os.makedirs(target)
    for relative in files:
        destination = os.path.join(target, relative.replace('/', os.sep))
        os.makedirs(os.path.dirname(destination), exist_ok=True)
        shutil.copy2(os.path.join(project, relative.replace('/', os.sep)), destination)
    return files


def main(argv=None):
    parser = argparse.ArgumentParser(description='Arbeitsordner und Beispiele von CANtrix.')
    parser.add_argument('--stage', metavar='ORDNER',
                        help='versionierte Beispiele des Projektordners für den Build in ORDNER legen')
    parser.add_argument('--prepare', metavar='ORDNER', help='ORDNER als Arbeitsordner anlegen und Beispiele kopieren')
    args = parser.parse_args(argv)
    if args.stage:
        files = stage_examples(resource_dir(), os.path.abspath(args.stage))
        print('%d Beispieldateien in %s' % (len(files), args.stage))
        return 0 if files else 1
    if args.prepare:
        copied = prepare_workspace(os.path.abspath(args.prepare))
        print('%d Beispieldateien kopiert nach %s' % (len(copied), args.prepare))
        return 0
    parser.print_help()
    return 0


if __name__ == '__main__':
    sys.exit(main())
