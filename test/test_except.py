#!/usr/bin/env python

from pytest import raises, mark
from msgpack import packb, unpackb, Unpacker, FormatError, StackError, OutOfData

import datetime
import sys


class DummyException(Exception):
    pass


def test_raise_on_find_unsupported_value():
    with raises(TypeError):
        packb(datetime.datetime.now())


def test_raise_from_object_hook():
    def hook(obj):
        raise DummyException

    raises(DummyException, unpackb, packb({}), object_hook=hook)
    raises(DummyException, unpackb, packb({"fizz": "buzz"}), object_hook=hook)
    raises(DummyException, unpackb, packb({"fizz": "buzz"}), object_pairs_hook=hook)
    raises(DummyException, unpackb, packb({"fizz": {"buzz": "spam"}}), object_hook=hook)
    raises(
        DummyException,
        unpackb,
        packb({"fizz": {"buzz": "spam"}}),
        object_pairs_hook=hook,
    )

    up = Unpacker(object_hook=hook)

    def up_unpack(x):
        up.feed(x)
        return up.unpack()

    raises(DummyException, up_unpack, packb({}))
    raises(DummyException, up_unpack, packb({"fizz": "buzz"}))
    raises(DummyException, up_unpack, packb({"fizz": "buzz"}))
    raises(DummyException, up_unpack, packb({"fizz": {"buzz": "spam"}}))
    raises(
        DummyException,
        up_unpack,
        packb({"fizz": {"buzz": "spam"}}),
    )


@mark.skipif(
    "not hasattr(sys, 'getrefcount') == True",
    reason="sys.getrefcount() is needed to pass this test",
)
def test_map_key_released_once_when_object_hook_raises():
    keys = []

    def hook(obj):
        keys.extend(obj)
        keys.extend(obj)
        raise DummyException

    # The map item callback already handed the key to the dict; releasing the
    # failed parse must not drop the key a second time.
    raises(DummyException, unpackb, packb({b"fizz": b"buzz"}), object_hook=hook)
    assert keys == [b"fizz", b"fizz"]
    assert keys[0] is keys[1]
    # Only the two references held by ``keys`` (plus getrefcount's argument).
    refcnt = sys.getrefcount(keys[0])
    assert refcnt == 3


def test_invalidvalue():
    incomplete = b"\xd9\x97#DL_"  # raw8 - length=0x97
    with raises(ValueError):
        unpackb(incomplete)

    with raises(OutOfData):
        unpacker = Unpacker()
        unpacker.feed(incomplete)
        unpacker.unpack()

    with raises(FormatError):
        unpackb(b"\xc1")  # (undefined tag)

    with raises(FormatError):
        unpackb(b"\x91\xc1")  # fixarray(len=1) [ (undefined tag) ]

    with raises(StackError):
        unpackb(b"\x91" * 3000)  # nested fixarray(len=1)


def test_strict_map_key():
    valid = {"unicode": 1, b"bytes": 2}
    packed = packb(valid, use_bin_type=True)
    assert valid == unpackb(packed, raw=False, strict_map_key=True)

    invalid = {42: 1}
    packed = packb(invalid, use_bin_type=True)
    with raises(ValueError):
        unpackb(packed, raw=False, strict_map_key=True)


def test_unpacker_should_not_crash_after_exception():
    up = Unpacker()  # default: strict_map_key=True
    up.feed(b"\x83\x73\xc4\x00")  # fixmap(3): int key (rejected) + empty bin8
    try:
        up.unpack()  # ValueError: int is not allowed for map key ...
    except Exception:
        pass
    up.skip()  # SIGSEGV (resumes from a corrupt parser context)


def test_unpacker_does_not_resume_failed_map_after_hook_error():
    received = []

    def hook(obj):
        received.append(obj)
        raise DummyException

    up = Unpacker(object_hook=hook)
    up.feed(packb([{b"fizz": b"buzz"}, 1]))
    with raises(DummyException):
        up.unpack()
    assert received == [{b"fizz": b"buzz"}]

    # Resuming the failed map would hand the already consumed key to the map
    # item callback again and overwrite the value in the dict the hook got.
    up.feed(b"\x00\x00")
    for _ in up:
        pass
    assert received == [{b"fizz": b"buzz"}]


@mark.skipif(
    "not hasattr(sys, 'getrefcount') == True",
    reason="sys.getrefcount() is needed to pass this test",
)
def test_unpacker_skip_error_keeps_previously_unpacked_objects():
    up = Unpacker()
    up.feed(packb([[1, 2]]))
    outer = up.unpack()
    inner = outer[0]
    refcnt = sys.getrefcount(inner)

    up.feed(b"\x91\x91\xc1")  # fixarray(1) [ fixarray(1) [ (undefined tag) ] ]
    with raises(FormatError):
        up.skip()
    assert sys.getrefcount(inner) == refcnt
    assert outer == [[1, 2]]
