import asyncio
from types import SimpleNamespace

import pytest

from custom_components.tuya_ipc_p2p.streaming import encoder as encoder_module
from custom_components.tuya_ipc_p2p.streaming import process_end
from custom_components.tuya_ipc_p2p.streaming.encoder import TuyaIpcP2pEncoder
from custom_components.tuya_ipc_p2p.streaming.encoder_arguments import (
    OUTPUT_FRAME_RATE,
    encoder_arguments,
)

from ..conftest import eventually

FRAME = b"frame."


@pytest.fixture
def source():
    """Return a camera that shows the same picture until the test takes it away."""
    return SimpleNamespace(picture=FRAME)


@pytest.fixture
def consumer():
    """Return a consumer that keeps what it is given."""
    received = bytearray()

    async def _write(chunk):
        received.extend(chunk)

    return SimpleNamespace(received=received, write=_write)


@pytest.fixture
def encoder(ffmpeg):
    return TuyaIpcP2pEncoder(str(ffmpeg.path))


async def test_a_quiet_camera_repeats_its_frame_at_a_steady_rate(
    encoder, source, consumer
):
    transcoding = asyncio.create_task(
        encoder.async_transcode(lambda: source.picture, consumer.write)
    )
    await eventually(lambda: consumer.received)
    consumer.received.clear()
    await asyncio.sleep(1)
    frames = consumer.received.count(FRAME)
    source.picture = None
    async with asyncio.timeout(1):
        await transcoding
    assert OUTPUT_FRAME_RATE / 2 < frames <= OUTPUT_FRAME_RATE + 1


async def test_a_camera_without_a_picture_ends_the_video(
    encoder, source, consumer, ffmpeg, caplog
):
    transcoding = asyncio.create_task(
        encoder.async_transcode(lambda: source.picture, consumer.write)
    )
    await eventually(lambda: consumer.received)
    source.picture = None
    async with asyncio.timeout(1):
        await transcoding
    assert len(ffmpeg.started) == 1
    assert ffmpeg.running == []
    assert "encoder ended with code" not in caplog.text


async def test_the_encoder_gets_each_new_picture(encoder, source, consumer):
    transcoding = asyncio.create_task(
        encoder.async_transcode(lambda: source.picture, consumer.write)
    )
    await eventually(lambda: consumer.received)
    source.picture = b"again."
    await eventually(lambda: b"again." in consumer.received)
    source.picture = None
    await transcoding


@pytest.mark.parametrize("behavior", ["", "flood", "tidy"])
async def test_a_consumer_that_leaves_ends_the_encoder(
    encoder, source, ffmpeg, behavior
):
    ffmpeg.behave(behavior)

    async def _write(_chunk):
        raise ConnectionResetError

    async with asyncio.timeout(1.5):
        await encoder.async_transcode(lambda: source.picture, _write)
    assert len(ffmpeg.started) == 1
    assert ffmpeg.running == []


async def test_a_cancelled_caller_ends_the_encoder(encoder, source, consumer, ffmpeg):
    transcoding = asyncio.create_task(
        encoder.async_transcode(lambda: source.picture, consumer.write)
    )
    await eventually(lambda: consumer.received)
    transcoding.cancel()
    with pytest.raises(asyncio.CancelledError):
        await transcoding
    assert ffmpeg.running == []


async def test_an_encoder_that_does_not_leave_is_killed(
    encoder, source, consumer, ffmpeg, monkeypatch
):
    monkeypatch.setattr(process_end, "GRACE_SECONDS", 0.2)
    monkeypatch.setattr(encoder_module, "EXIT_GRACE_SECONDS", 0.2)
    monkeypatch.setattr(encoder_module, "STALL_TIMEOUT_SECONDS", 0.5)
    ffmpeg.behave("stubborn")
    transcoding = asyncio.create_task(
        encoder.async_transcode(lambda: source.picture, consumer.write)
    )
    await eventually(lambda: consumer.received)
    source.picture = None
    async with asyncio.timeout(2):
        await transcoding
    assert ffmpeg.running == []


async def test_a_second_cancellation_kills_the_encoder_at_once(
    encoder, source, consumer, ffmpeg
):
    ffmpeg.behave("stubborn")
    transcoding = asyncio.create_task(
        encoder.async_transcode(lambda: source.picture, consumer.write)
    )
    await eventually(lambda: consumer.received)
    transcoding.cancel()
    await asyncio.sleep(0.1)
    assert ffmpeg.running
    transcoding.cancel()
    async with asyncio.timeout(1):
        with pytest.raises(asyncio.CancelledError):
            await transcoding
    assert ffmpeg.running == []


async def test_a_failure_of_the_encoder_is_logged(
    encoder, source, consumer, ffmpeg, caplog
):
    ffmpeg.behave("crash")
    await encoder.async_transcode(lambda: source.picture, consumer.write)
    assert "ended with code 8: Unknown encoder 'libx264'" in caplog.text
    assert ffmpeg.running == []


async def test_an_encoder_that_is_not_installed(source, consumer, caplog, tmp_path):
    encoder = TuyaIpcP2pEncoder(str(tmp_path / "missing"))
    await encoder.async_transcode(lambda: source.picture, consumer.write)
    assert "Failed to start the video encoder" in caplog.text


async def test_a_talkative_encoder_does_not_block(encoder, source, consumer, ffmpeg):
    ffmpeg.behave("noisy")
    transcoding = asyncio.create_task(
        encoder.async_transcode(lambda: source.picture, consumer.write)
    )
    await eventually(lambda: consumer.received)
    source.picture = None
    async with asyncio.timeout(1):
        await transcoding


async def test_an_encoder_without_output_is_given_up_after_30_seconds(
    encoder, source, consumer, ffmpeg, clock, caplog
):
    ffmpeg.behave("silent")
    transcoding = asyncio.create_task(
        encoder.async_transcode(lambda: source.picture, consumer.write)
    )
    await clock.eventually(lambda: ffmpeg.started)
    await clock.advance(29)
    assert not transcoding.done()
    await clock.advance(2)
    await clock.eventually(transcoding.done)
    assert "The video stopped for 30 s" in caplog.text
    assert ffmpeg.running == []


async def test_a_consumer_that_stops_reading_is_given_up(
    encoder, source, ffmpeg, monkeypatch
):
    monkeypatch.setattr(encoder_module, "STALL_TIMEOUT_SECONDS", 0.3)

    async def _never_accept(_chunk):
        await asyncio.Event().wait()

    async with asyncio.timeout(2):
        await encoder.async_transcode(lambda: source.picture, _never_accept)
    assert ffmpeg.running == []


def test_the_output_is_h264_over_mpeg_ts_at_a_fixed_rate():
    arguments = encoder_arguments()
    assert arguments[arguments.index("-c:v") + 1] == "libx264"
    assert arguments[arguments.index("-f", arguments.index("-c:v")) + 1] == "mpegts"
    assert arguments[arguments.index("-framerate") + 1] == str(OUTPUT_FRAME_RATE)
    # A JPEG sequence carries no timestamps, so the declared input rate is
    # what keeps stream time running at the speed of the clock.
    assert arguments[arguments.index("-f") + 1] == "mjpeg"
    assert arguments[arguments.index("-i") + 1] == "pipe:0"
    # The camera declares a 4:3 pixel aspect ratio in its JPEG headers, which
    # would have every player stretch a 640x480 frame to 16:9.
    assert arguments[arguments.index("-vf") + 1] == "setsar=1"
