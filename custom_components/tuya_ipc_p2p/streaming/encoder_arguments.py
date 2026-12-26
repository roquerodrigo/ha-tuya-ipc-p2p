"""Command line of the encoder."""

# The camera sends a couple of frames a second and a JPEG sequence carries no
# timestamps, so an encoder times the frames off its own assumed rate and
# stream time advances several times faster than the clock. Feeding the latest
# frame at a fixed cadence — repeating it whenever the camera goes quiet —
# gives the encoder presentation times that match the times frames really have.
OUTPUT_FRAME_RATE = 10

# Keyframes every two seconds, so a consumer that joins mid-stream starts
# decoding quickly and Home Assistant can cut HLS segments.
_KEYFRAME_INTERVAL_SECONDS = 2


def encoder_arguments() -> list[str]:
    """
    Return the ffmpeg arguments that turn the JPEG sequence into MPEG-TS H.264.

    The device only ever produces MJPEG, and every consumer that matters —
    Home Assistant's own HLS pipeline, the HomeKit bridges — needs H.264:
    handing them MJPEG produces a playlist no browser decodes and an accessory
    with nothing to show. Quality per bit is traded for speed because this
    runs alongside everything else on the host.
    """
    return [
        "-hide_banner",
        "-nostats",
        "-loglevel",
        "error",
        "-f",
        "mjpeg",
        "-framerate",
        str(OUTPUT_FRAME_RATE),
        "-i",
        "pipe:0",
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-tune",
        "zerolatency",
        "-profile:v",
        "baseline",
        "-pix_fmt",
        "yuv420p",
        # The camera writes a JFIF density of 640x480 in "aspect ratio" units,
        # which decodes as a pixel aspect ratio of 4:3 — so a 640x480 frame
        # claims to be displayed at 16:9 and every player stretches it. The
        # pixels are square; the header is wrong. Declaring that here is what
        # keeps the picture 4:3, and snapshots never showed the fault because
        # an <img> ignores the field entirely.
        "-vf",
        "setsar=1",
        "-bf",
        "0",
        "-g",
        str(OUTPUT_FRAME_RATE * _KEYFRAME_INTERVAL_SECONDS),
        "-f",
        "mpegts",
        "pipe:1",
    ]
