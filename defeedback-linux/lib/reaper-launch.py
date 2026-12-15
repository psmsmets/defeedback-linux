#!/usr/bin/env python3
"""Select USB or AES67 audio, prepare REAPER preferences, and launch REAPER."""
import argparse
import configparser
import fcntl
import logging
import os
from pathlib import Path
import re
import signal
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))
from session_log import Session, audio_health, debug_snapshot, run_logged
import startup_config


def detect_cards(asound=Path('/proc/asound')):
    cards = []
    for directory in sorted(asound.glob('card[0-9]*')):
        streams = list(directory.glob('stream[0-9]*'))
        if not streams or not (directory / 'id').is_file():
            continue
        identifier = (directory / 'id').read_text().strip()
        text = '\n'.join(path.read_text() for path in streams)
        description = identifier + ' ' + text.split('\n', 1)[0]
        lower = description.lower()
        family = None
        if 'scarlett' in lower or 'focusrite' in lower:
            family = 'focusrite'
        elif identifier.lower().startswith('evo8'):
            family = 'evo8'
        elif identifier.lower().startswith('u192k'):
            family = 'behringer'
        elif identifier.lower().startswith('cq'):
            family = 'cq'
        elif identifier.lower().startswith('sq'):
            family = 'sq'
        elif identifier.lower().startswith('qu'):
            family = 'qu'
        if not family:
            continue
        # USB stream descriptors report capture and playback capabilities separately.
        counts = {'Capture': [], 'Playback': []}
        for direction, section in re.findall(
                r'(?m)^(Capture|Playback):\s*\n(.*?)(?=^(?:Capture|Playback):|\Z)',
                text, re.S):
            counts[direction].extend(int(value) for value in re.findall(r'Channels:\s*(\d+)', section))
        if not all(counts.values()):
            continue
        cards.append(dict(id=identifier, family=family,
                          inputs=max(counts['Capture']), outputs=max(counts['Playback'])))
    return cards


def select_card(cards, requested):
    matches = cards
    if requested != 'auto':
        matches = [card for card in cards if requested in
                   (card['family'], card['id'], 'hw:' + card['id'])]
    elif any(card['family'] == 'focusrite' for card in cards):
        matches = [card for card in cards if card['family'] == 'focusrite']
    if not matches:
        raise LookupError('No matching USB capture/playback device found.')
    if len(matches) != 1:
        names = ', '.join('hw:' + card['id'] for card in matches)
        raise RuntimeError('Multiple matching USB devices: ' + names + '. Select one with --device or DEFEEDBACK_DEVICE.')
    return matches[0]


def routing(card, requested_count):
    family = card['family']
    first_input = 1
    if family == 'cq':
        model = card['id'].upper()
        if model.startswith('CQ12T'):
            maximum, first_input = 5, 6
        elif model.startswith(('CQ18T', 'CQ20B')):
            maximum, first_input = 8, 9
        else:
            raise RuntimeError('Unknown CQ model: ' + card['id'] + '. Its return mapping must be configured first.')
    else:
        maximum = {'focusrite': 4, 'evo8': 4, 'behringer': 2, 'sq': 8, 'qu': 8}[family]
    available = min(card['inputs'] - first_input + 1, card['outputs'], maximum)
    count = requested_count
    if count is None:
        choices = (5,) if family == 'cq' and maximum == 5 else (8, 4, 2, 1)
        count = next((value for value in choices if value <= available), None)
    if count is None or not 1 <= count <= available:
        raise RuntimeError('Requested routing exceeds the USB device channel capacity.')
    return count, first_input


def sample_rate(card):
    # Offline INI generation supplies the ALSA ID without a detected family.
    return '96000' if (card.get('family') == 'behringer'
                       or card['id'].lower().startswith('u192k')) else '48000'


def ini_config(card, seed=None):
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.optionxform = str
    if seed is not None:
        parser.read(seed)
    if not parser.has_section('reaper'):
        parser.add_section('reaper')
    section = parser['reaper']
    defaults = {
        'linux_auto_pasuspend': '1', 'linux_disable_pm': '1', 'linux_mlockall': '0',
        'projsmpterateuseproj': '1', 'projsrate': sample_rate(card),
        'vstpath': '~/.vst;~/.vst3', 'workthreads': '4',
    }
    for key, value in defaults.items():
        section.setdefault(key, value)
    if sample_rate(card) == '96000':
        section['projsrate'] = '96000'
    # Prevent captured machine-specific projects from being restored at startup.
    for key in list(section):
        if key in ('lastproject', 'lastprojuiref') or key.startswith('projecttab'):
            del section[key]
    section.update({
        'alsa_indev': 'hw:' + card['id'], 'alsa_outdev': 'hw:' + card['id'],
        'alsa_rtprio': '50', 'linux_audio_mode': '1',
        'linux_audio_bits': '24', 'linux_audio_bsize': '64', 'linux_audio_bufs': '3',
        'linux_audio_srate': sample_rate(card), 'linux_audio_srateor': '0',
        'linux_audio_nch_in': str(card['inputs']),
        'linux_audio_nch_out': str(card['outputs']), 'projecttabs': '0',
    })
    return parser


def prepare_ini(path, seed, card):
    parser = ini_config(card, path if path.exists() else seed)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.defeedback-ini-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as handle:
            parser.write(handle, space_around_delimiters=False)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def main():
    ini_mode = '--print-ini' in sys.argv[1:]
    parser = argparse.ArgumentParser(prog='defeedback-linux audio ini' if ini_mode else 'defeedback-linux run',
        description='Print a minimal REAPER device INI without launching audio.' if ini_mode else __doc__)
    parser.add_argument('--debug', action='store_true', default=os.environ.get('DEFEEDBACK_DEBUG') == '1',
                        help='extra text diagnostics without recording audio')
    parser.add_argument('--device', default=os.environ.get('DEFEEDBACK_DEVICE', 'auto'),
                        help=('auto, focusrite, evo8, behringer, cq, sq, qu, or an exact ALSA card ID' if ini_mode
                              else 'auto, aes67, focusrite, evo8, behringer, cq, sq, qu, or an exact ALSA card ID'))
    parser.add_argument('--channels', type=int, choices=(1, 2, 4, 5, 8),
                        default=os.environ.get('DEFEEDBACK_CHANNELS'),
                        help=argparse.SUPPRESS if ini_mode else 'override the default path count')
    parser.add_argument('--print-ini', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--inputs', type=int, help='capture port count for offline INI generation' if ini_mode else argparse.SUPPRESS)
    parser.add_argument('--outputs', type=int, help='playback port count for offline INI generation' if ini_mode else argparse.SUPPRESS)
    parser.add_argument('--detect', action='store_true', help=argparse.SUPPRESS if ini_mode else 'print the selected device and routing without launching')
    parser.add_argument('--missing-audio', choices=('skip', 'error'),
                        default=os.environ.get('DEFEEDBACK_MISSING_AUDIO', 'skip'),
                        help=argparse.SUPPRESS if ini_mode else 'skip startup successfully (default) or report an error when USB audio is absent')
    parser.add_argument('--raw', action='store_true', help=argparse.SUPPRESS if ini_mode else 'launch with saved REAPER preferences and the supplied arguments')
    args, reaper_args = parser.parse_known_args()
    if args.device == 'aes67' and (args.raw or args.print_ini):
        parser.error('--device aes67 uses the managed JACK profile; it cannot be combined with --raw or --print-ini')
    if args.inputs is not None or args.outputs is not None:
        if not args.print_ini or args.inputs is None or args.outputs is None:
            parser.error('Use defeedback-linux audio ini with both --inputs and --outputs')
        if min(args.inputs, args.outputs) < 1:
            parser.error('Input and output port counts must be positive')
        if not re.fullmatch(r'hw:[a-zA-Z0-9_-]+', args.device):
            parser.error('Offline INI generation requires an exact --device hw:CARD_ID')
    if args.print_ini:
        if args.raw or args.detect or reaper_args or args.channels is not None:
            parser.error('--print-ini cannot be combined with --raw, --detect, --channels, or REAPER arguments')
        if args.inputs is not None:
            card = dict(id=args.device[3:], inputs=args.inputs, outputs=args.outputs)
        else:
            try:
                card = select_card(detect_cards(), args.device)
            except LookupError as error:
                raise RuntimeError(str(error)) from error
        ini_config(card).write(sys.stdout, space_around_delimiters=False)
        return 0
    home = Path.home()
    app = home / '.local/share/defeedback'
    state = Path(os.environ.get('XDG_STATE_HOME', home / '.local/state')) / 'defeedback'
    state.mkdir(parents=True, exist_ok=True)
    with Session('reaper', args.debug) as session:
        logger = session.logger
        with open(state / 'reaper.lock', 'w') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                logger.info('De-Feedback REAPER is already running.')
                return 0
            environment = os.environ.copy()
            environment.pop('DEFEEDBACK_TEMPLATE_SAMPLE_RATE', None)
            selected_id = None
            if args.debug:
                debug_snapshot(session)
            if not args.raw:
                card = None
                if args.device != 'aes67':
                    deadline = time.monotonic() + (0 if args.detect else 10)
                    cards = detect_cards()
                    while not cards and time.monotonic() < deadline:
                        time.sleep(0.5)
                        cards = detect_cards()
                    try:
                        card = select_card(cards, args.device)
                    except LookupError as error:
                        logger.warning('%s', error)
                        if args.device == 'auto' and startup_config.enabled():
                            card = None
                        elif args.missing_audio == 'skip' and not args.detect:
                            logger.info('REAPER startup skipped: no matching USB device and no enabled automatic AES67 fallback.')
                            return 0
                        else:
                            raise RuntimeError(str(error)) from error
                if card is None:
                    count = args.channels or 4
                    if count not in (1, 2, 4, 8):
                        raise RuntimeError('AES67 supports 1, 2, 4, or 8 mono paths; the default is 4.')
                    profile = startup_config.reaper_ini()
                    if not profile.is_file() or not shutil.which('pw-jack'):
                        raise RuntimeError('AES67 is missing its REAPER profile or pw-jack. Prepare the profile with aes67 enable first.')
                    logger.info('AES67 EARLY_LAUNCH requested: %s mono paths; readiness checks will run after process launch, not gate it.', count)
                    if args.detect:
                        print('Selected AES67: %s mono paths; readiness not checked.' % count)
                        return 0
                    environment['DEFEEDBACK_TRANSPORT'] = 'aes67'
                    if not reaper_args:
                        environment.update(DEFEEDBACK_TEMPLATE_PROFILE='automatic',
                                           DEFEEDBACK_TEMPLATE_CHANNELS=str(count),
                                           DEFEEDBACK_TEMPLATE_FIRST_INPUT='1',
                                           DEFEEDBACK_TEMPLATE_OUTPUT=str(state / ('defeedback-aes67-' + str(count) + 'ch.RPP')),
                                           DEFEEDBACK_TEMPLATE_LOG=str(state / ('logs/template-aes67-' + str(count) + 'ch.log')))
                        reaper_args = ['-new', str(app / 'reaper/create-template.lua')]
                    reaper_args = ['-newinst', '-cfgfile', str(profile)] + reaper_args
                else:
                    environment['DEFEEDBACK_TRANSPORT'] = 'usb'
                    selected_id = card['id']
                    count, first_input = routing(card, args.channels)
                    rate = sample_rate(card)
                    logger.info('Selected hw:%s (%s), %s mono paths, inputs %s–%s to outputs 1–%s; %s Hz, 24-bit, 64 samples, 3 periods.',
                                 card['id'], card['family'], count, first_input, first_input + count - 1, count, rate)
                    if args.detect:
                        print(('Selected hw:%s (%s): %s mono paths, inputs %s–%s to outputs 1–%s; '
                               '%s Hz, 24-bit, 64 samples, 3 periods.') %
                              (card['id'], card['family'], count, first_input, first_input + count - 1, count, rate))
                        return 0
                    resource = Path(os.environ.get('XDG_CONFIG_HOME', home / '.config')) / 'REAPER'
                    source = app / 'reaper'
                    seed = resource / 'reaper.ini'
                    safe_id = re.sub(r'[^a-zA-Z0-9_-]', '_', card['id'])
                    ini = resource / ('reaper-defeedback-' + safe_id + '.ini')
                    prepare_ini(ini, seed, card)
                    if not reaper_args:
                        if rate == '96000':
                            environment['DEFEEDBACK_TEMPLATE_SAMPLE_RATE'] = rate
                        project = state / ('defeedback-' + safe_id + '-' + str(count) + 'ch.RPP')
                        environment.update(DEFEEDBACK_TEMPLATE_PROFILE='automatic',
                                           DEFEEDBACK_TEMPLATE_CHANNELS=str(count),
                                           DEFEEDBACK_TEMPLATE_FIRST_INPUT=str(first_input),
                                           DEFEEDBACK_TEMPLATE_OUTPUT=str(project),
                                           DEFEEDBACK_TEMPLATE_LOG=str(state / 'logs' / ('template-' + safe_id + '-' + str(count) + 'ch.log')))
                        reaper_args = ['-new', str(source / 'create-template.lua')]
                    reaper_args = ['-newinst', '-cfgfile', str(ini)] + reaper_args
            wine = home / '.local/opt/defeedback-wine-dcomp/runtime/bin'
            executable = home / '.local/opt/REAPER/reaper'
            if not all(path.is_file() and os.access(path, os.X_OK)
                       for path in (wine / 'wine', wine / 'wineserver', executable)):
                raise RuntimeError('Patched Wine or REAPER is missing. Run setup-defeedback.sh first.')
            for key in ('WINEPREFIX', 'WINEARCH', 'WINEDLLOVERRIDES'):
                environment.pop(key, None)
            environment.update(WINELOADER=str(wine / 'wine'), WINESERVER=str(wine / 'wineserver'),
                               PATH=str(wine) + os.pathsep + environment.get('PATH', ''))
            logger.info('LAUNCH transport=%s executable=%s project=%s',
                        environment.get('DEFEEDBACK_TRANSPORT', 'manual' if args.raw else 'usb'),
                        executable, environment.get('DEFEEDBACK_TEMPLATE_OUTPUT', 'explicit/saved'))
            environment.setdefault('WINEDEBUG', '-all,err+all')
            if args.debug:
                environment['WINEDEBUG'] = '+timestamp,+pid,+tid,err+all,warn+all'
                environment['PIPEWIRE_DEBUG'] = '3'
                logger.debug('REAPER arguments=%s', reaper_args)
            command = [str(executable)] + reaper_args
            if not args.raw and environment.get('DEFEEDBACK_TRANSPORT') == 'aes67':
                command.insert(0, shutil.which('pw-jack') or 'pw-jack')
            return run_logged(command, session, environment,
                              health=audio_health(selected_id, environment.get('DEFEEDBACK_TRANSPORT') == 'aes67'))


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, RuntimeError, configparser.Error) as error:
        logging.error('%s', error)
        sys.exit(1)
