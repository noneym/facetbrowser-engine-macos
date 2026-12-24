#!/usr/bin/env python3
"""
Prints the ninja targets that compile the files changed by the FacetBrowser
Engine patches, one per line, for github_build.sh to build before anything
else.

usage: facet_preflight.py <engine patches dir> <file with `ninja -t inputs chrome chromedriver` output>

A patched Blink .idl is represented by the objects compiled from the V8 binding
generated from it. `binding.cc^` would not do: ninja builds the first user of
the file, which is the stamp of the action that writes it, so only the
generator would run. The objects are looked up with `ninja -t query` in
out/Default (the working directory is the source tree). If that finds none,
the `^` target is printed after all and stderr says the file is not compiled.
Files that are not an input of either target on this platform are reported on stderr
and left out.
"""

import re
import subprocess
import sys
from pathlib import Path

_PATCH_DIRS = ('extra/fingerprint/', 'extra/facet/')
_SOURCE_SUFFIXES = ('.cc', '.cpp', '.c', '.mm', '.m')


def patched_sources(patches_dir):
    """Translation units touched by the engine's own patches, in series order"""
    sources = []
    for entry in (patches_dir / 'series').read_text(encoding='utf-8').splitlines():
        entry = entry.strip()
        if not entry.startswith(_PATCH_DIRS):
            continue
        for line in (patches_dir / entry).read_text(encoding='utf-8').splitlines():
            if not line.startswith('+++ b/'):
                continue
            path = line[len('+++ b/'):].split('\t')[0].strip()
            idl = re.fullmatch(r'third_party/blink/renderer/(core|modules)/.*/(\w+)\.idl', path)
            if idl:
                path = 'gen/third_party/blink/renderer/bindings/{}/v8/v8_{}.cc'.format(*idl.groups())
            elif path.endswith(_SOURCE_SUFFIXES):
                path = '../../' + path
            else:
                continue
            if path not in sources:
                sources.append(path)
    return sources


def generated_source_objects(sources, known):
    """{generated source: the objects compiled from it that the build needs}"""
    result = subprocess.run(
        ('ninja', '-C', 'out/Default', '-t', 'query', *sources),
        check=True, stdout=subprocess.PIPE, universal_newlines=True)
    objects = {}
    current = None
    in_outputs = False
    for line in result.stdout.splitlines():
        if not line.strip():
            continue
        if not line.startswith(' '):
            current = objects.setdefault(line.strip().rstrip(':'), [])
            in_outputs = False
        elif not line.startswith('    '):
            in_outputs = line.strip() == 'outputs:'
        elif in_outputs and current is not None:
            output = line.strip()
            if output.endswith(('.o', '.obj')) and output in known and output not in current:
                current.append(output)
    return objects


def main():
    patches_dir, inputs_file = Path(sys.argv[1]), Path(sys.argv[2])
    known = {line.strip() for line in inputs_file.read_text(encoding='utf-8').splitlines()}
    sources = patched_sources(patches_dir)
    generated = [source for source in sources if source.startswith('gen/') and source in known]
    objects = {}
    if generated:
        try:
            objects = generated_source_objects(generated, known)
        except (OSError, subprocess.CalledProcessError) as exc:
            print('Preflight: could not list the objects of generated files: {}'.format(exc),
                  file=sys.stderr)
    targets = []
    for source in sources:
        if source in generated:
            if objects.get(source):
                targets.extend(obj for obj in objects[source] if obj not in targets)
            else:
                # Still runs the generator, which checks the .idl
                targets.append(source + '^')
                print('Preflight: no object found, generated but NOT compiled: ' + source,
                      file=sys.stderr)
        elif source in known:
            targets.append(source + '^')
        else:
            print('Preflight: not an input of chrome or chromedriver, skipped: ' + source, file=sys.stderr)
    for target in targets:
        print(target)


if __name__ == '__main__':
    main()
