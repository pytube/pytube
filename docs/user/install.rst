.. _install:

Installation of pytube
======================

This guide assumes you already have python and pip installed.

To install pytube, run the following command in your terminal::

    $ pip install pytube

To download videos that YouTube serves as separate video and audio streams
(most of them, at most resolutions), pytube merges the two with
`FFmpeg <https://ffmpeg.org>`_. Install it with your system's package manager
(for example ``apt install ffmpeg`` or ``brew install ffmpeg``) and make sure
``ffmpeg`` is on your ``PATH``. Audio-only and single-stream downloads don't
need it.

Clients that need JavaScript (optional)
---------------------------------------

Some InnerTube clients (``WEB``, ``TV``, ``WEB_SAFARI``, ...) return
signatures and ``n`` values that only YouTube's player JavaScript can solve.
Install the extra and a JavaScript runtime (``node``, ``deno``, ``bun`` or
``quickjs``) on your ``PATH`` to use them::

    $ pip install "pytube[js]"

See :ref:`js`.

Get the Source Code
-------------------

pytube is actively developed on GitHub, where the source is `available <https://github.com/pytube/pytube>`_.

You can either clone the public repository::

    $ git clone https://github.com/pytube/pytube.git

Or, download the `tarball <https://github.com/pytube/pytube/tarball/master>`_::

    $ curl -OL https://github.com/pytube/pytube/tarball/master
    # optionally, zipball is also available (for Windows users).

Once you have a copy of the source, you can embed it in your Python package, or install it into your site-packages by running::

    $ cd pytube
    $ python -m pip install .
