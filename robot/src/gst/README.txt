Two plugins of GStreamer, an open source video toolkit (https://gstreamer.freedesktop.org). Only for Jibos with the 2018
software: their live video needs them and they are missing there. The installer copies them to /usr/lib/gstreamer-1.0;
undo removes them. They are not part of Jibo Avatar and not made by its author.

  libgstmatroska.so  from gstreamer1.0-plugins-good 1.8.3-1ubuntu0.5 (Ubuntu 16.04, armhf), unchanged
                     sha256 5a15469b8de3c62cfce8d782968d49fda7429409d9a44689f48ac0c37dbd5e90
  libgstvorbis.so    from gstreamer1.0-plugins-base 1.8.3-1ubuntu0.3 (Ubuntu 16.04, armhf), unchanged
                     sha256 e93f6becc0d8b3680584da17d4cbdf6279bf95d5f2b6ae7fb8c5c5d8d7fdfafb

Licence: GNU LGPL (LGPL-2.1.txt); authors and details in the two COPYRIGHT files.
Source code, as Ubuntu built it (the .orig, .debian and .dsc files of those versions):
  http://archive.ubuntu.com/ubuntu/pool/main/g/gst-plugins-good1.0/
  http://archive.ubuntu.com/ubuntu/pool/main/g/gst-plugins-base1.0/
You may replace them with your own build of GStreamer 1.8.
