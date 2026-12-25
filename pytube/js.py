"""Run YouTube's player JavaScript, to decipher signatures and ``n`` values.

Needs the optional ``pytube[js]`` extra (the yt-dlp-ejs solver, licensed
Unlicense, with MIT and ISC parts) and one of node, deno, bun or quickjs on
the PATH. The core of pytube does not import this unless a stream needs it.
"""
import importlib.util
import json
import logging
import os
import shutil
import subprocess  # nosec: runs the first JavaScript runtime on the PATH
import tempfile
from collections.abc import Iterable

from pytube.exceptions import InterpretationError, JSSolverUnavailable

logger = logging.getLogger(__name__)

# Runtime executables in order of preference, with the arguments before the
# script path. quickjs also ships as ``quickjs``.
RUNTIMES = (
    ('node', ()),
    ('deno', ('run',)),
    ('bun', ('run',)),
    ('qjs', ()),
    ('quickjs', ()),
)
RUN_TIMEOUT = 120
# Answers by (hash of player, kind, challenge); a player has few challenges.
_answers: dict[tuple[int, str, str], str] = {}


def runtime() -> tuple[str, ...]:
    """The command start of the first JavaScript runtime on the PATH.

    :raises JSSolverUnavailable: if there is none.
    """
    for name, args in RUNTIMES:
        path = shutil.which(name)
        if path:
            return (path, *args)
    raise JSSolverUnavailable('No JavaScript runtime found')


def available() -> bool:
    """Whether the solver package is installed and a runtime is on the PATH."""
    try:
        _bundles()
        runtime()
    except JSSolverUnavailable:
        return False
    return True


def _bundles() -> tuple[str, str]:
    if importlib.util.find_spec('yt_dlp_ejs') is None:
        raise JSSolverUnavailable('The yt-dlp-ejs package is not installed')
    from yt_dlp_ejs.yt import solver
    return solver.lib(), solver.core()


def solve(
    player_js: str,
    n: Iterable[str] = (),
    sig: Iterable[str] = (),
    js_url: str = 'the player',
) -> tuple[dict[str, str], dict[str, str]]:
    """Decipher ``n`` values and signatures with the player JavaScript.

    :param str player_js:
        The contents of base.js.
    :param n:
        ``n`` query values of stream urls.
    :param sig:
        Ciphered signatures (the ``s`` of a ``signatureCipher``).
    :param str js_url:
        Only named in errors.
    :returns:
        Two dicts, the answers for ``n`` and for ``sig`` by challenge.
    :raises JSSolverUnavailable: the package or a runtime is missing.
    :raises InterpretationError: the solver could not read the player.
    """
    key = hash(player_js)
    wanted = {
        'n': list(dict.fromkeys(n)),
        'sig': list(dict.fromkeys(sig)),
    }
    todo = [
        {'type': kind, 'challenges': [
            c for c in challenges if (key, kind, c) not in _answers
        ]}
        for kind, challenges in wanted.items()
    ]
    todo = [r for r in todo if r['challenges']]
    if todo:
        lib, core = _bundles()
        command = runtime()
        request = {'type': 'player', 'player': player_js, 'requests': todo}
        script = (
            f'{lib}\nvar require = (name) => lib.lib[name];\n{core}\n'
            f'console.log(JSON.stringify(jsc.default({json.dumps(request)})));\n'
        )
        output = _run(command, script, js_url)
        try:
            result = json.loads(output)
            responses = result['responses']
            if result.get('type') != 'result':
                raise ValueError(result)
        except (ValueError, KeyError, TypeError) as e:
            raise InterpretationError(js_url, f'bad solver output: {e}') from e
        for req, response in zip(todo, responses, strict=True):
            if response.get('type') != 'result':
                raise InterpretationError(
                    js_url, str(response.get('error'))[:300]
                )
            for challenge, answer in response['data'].items():
                _answers[(key, req['type'], challenge)] = answer
    return tuple(
        {c: _answers[(key, kind, c)] for c in wanted[kind]}
        for kind in ('n', 'sig')
    )


def _run(command: tuple[str, ...], script: str, js_url: str) -> str:
    fd, path = tempfile.mkstemp(suffix='.js', prefix='pytube-')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(script)
        try:
            done = subprocess.run(  # noqa: S603
                [*command, path], capture_output=True, text=True,
                encoding='utf-8', timeout=RUN_TIMEOUT, check=False,
            )
        except subprocess.TimeoutExpired as e:
            raise InterpretationError(js_url, 'the JavaScript timed out') from e
    finally:
        os.unlink(path)
    if done.returncode != 0:
        raise InterpretationError(
            js_url, f'{command[0]} failed: {done.stderr.strip()[-300:]}'
        )
    return done.stdout
