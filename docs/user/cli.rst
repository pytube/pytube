.. _cli:

Command-line interface (CLI)
=============================

Pytube also ships with a tiny CLI for interacting with videos and playlists.

To download the highest resolution stream with both video and audio (when
YouTube only offers them as separate streams, they're downloaded and merged
with `ffmpeg <https://ffmpeg.org>`_, which needs to be installed):

.. code:: bash

    $ pytube https://www.youtube.com/watch?v=2lAe1cqCOXo

To view available streams:

.. code:: bash

    $ pytube https://www.youtube.com/watch?v=2lAe1cqCOXo --list

To download a specific stream, use the itag

.. code:: bash

    $ pytube https://www.youtube.com/watch?v=2lAe1cqCOXo --itag=22

To get a list of all subtitles (caption codes)

.. code:: bash

    $ pytube https://www.youtube.com/watch?v=2lAe1cqCOXo --list-captions

To download a specific subtitle (caption code) - in this case the
English subtitles (in srt format) - use:

.. code:: bash

    $ pytube https://www.youtube.com/watch?v=2lAe1cqCOXo -c en

It is also possible to just download the audio stream (default AAC/mp4):

.. code:: bash

    $ pytube https://www.youtube.com/watch?v=2lAe1cqCOXo -a

To list all command line options, simply type

.. code:: bash

    $ pytube --help


If you're filing a bug report, the flag-based command line has a switch called
``--build-playback-report``, which bundles up the state, allowing others
to easily replay your issue.


Commands
--------

The commands below do more than the options above. Each one starts with a
command word: ``info``, ``search``, ``captions``, ``streams``, ``playlist`` or
``download``. Anything else on the command line is read as described above.
Their options are not those of the flag-based command line (``-a`` is a switch
here, and ``-f`` is not used), so see ``pytube COMMAND --help``.

The commands write data to stdout (so it can be piped) and progress and
messages to stderr. The progress bar is only drawn on a terminal. ``-q`` prints
errors only, ``-v`` and ``-vv`` log what pytube does to stderr, and ``--logfile
FILE`` writes the full log to a file with or without ``-v``.

Exit status is 0 when done, 1 when a URL failed (the others are still handled),
2 for a bad command line, 130 when interrupted with Ctrl-C and 143 when
terminated.

Everywhere a URL is expected you can give several, a playlist or a channel
(``/@handle``, ``/channel/``, ``/c/``, ``/user/``), or ``-`` to read URLs from
stdin, one per line (blank lines and lines starting with ``#`` are skipped).
``-n N`` limits search results, or the videos taken from a playlist or channel.

.. code:: bash

    $ pytube info URL                   # title, author, length, views, published, thumbnail, url, id
    $ pytube search python tutorial -n 5  # url, title, duration, tab separated
    $ pytube streams URL                # a table on a terminal, tab separated when piped
    $ pytube captions URL               # caption codes and names
    $ pytube captions URL -c en         # the English captions as SRT on stdout
    $ pytube captions URL -c en -o subs/    # or in a file, here ``subs/<title> (en).srt``

SRT on stdout is for one video; give several, a playlist or a channel an ``-o``
directory.

``download`` takes the best video, with its audio merged in by ffmpeg when
YouTube serves them apart, unless told otherwise: ``--itag N``, ``-r 720p``,
``-a`` for the audio only (``--audio-format mp4|m4a|webm`` picks the container)
and ``--audio-track es`` for a language or track name instead of the original
one. A download that times out is retried ``--retries N`` times (default 3).

``-o PATH`` is the exact file for one video, and a directory for several
videos, for a playlist or channel, or when it is, or ends with ``/``, a
directory. Without it, a video is saved in the current directory and a playlist
or channel in a directory named after it. ``-o -`` writes one video to stdout,
which it refuses to do to a terminal.

Files are written whole or not at all, and an existing file is never replaced
unless you pass ``--force``; one that is already complete is skipped.

.. code:: bash

    $ pytube download URL1 URL2 -o videos/
    $ pytube download "https://www.youtube.com/@somechannel" -n 10
    $ pytube download URL -a --audio-track es -o - | mpv -
    $ pytube playlist PLS1QulWo1RIaJECMeUT4LFwJ-ghgoSH6n --list   # the video URLs
    $ cat urls.txt | pytube download -
