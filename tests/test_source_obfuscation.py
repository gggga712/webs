import pytest

from engines.source_obfuscation import SourceTransformError, transform_luau_source


def test_removes_comments_but_preserves_strings_and_newlines():
    source = 'local a = "-- keep" -- remove me\nlocal b = [=[-- keep too]=]\nreturn a .. b'
    output, stats = transform_luau_source(source, minify=True)
    assert '"-- keep"' in output
    assert '[=[-- keep too]=]' in output
    assert "remove me" not in output
    assert output.count("\n") >= 2
    assert stats == {"commentsRemoved": 1, "numbersMasked": 0, "stringsEncoded": 0}


def test_masks_numbers_without_touching_strings_or_comments():
    source = 'local a = 42\nlocal b = "42" -- 99\nreturn a .. 1.5'
    output, stats = transform_luau_source(source, mask_numbers=True)
    assert "local a = (42)" in output
    assert '"42"' in output
    assert "-- 99" not in output
    assert "(1.5)" in output
    assert stats["numbersMasked"] == 2


def test_numeric_masking_does_not_break_concat_tokens():
    output, _ = transform_luau_source('return 1..".", 2', mask_numbers=True)
    assert '(1)..".", (2)' in output


def test_rejects_empty_or_oversized_source():
    with pytest.raises(SourceTransformError):
        transform_luau_source(" ")
    with pytest.raises(SourceTransformError, match="1 MB"):
        transform_luau_source("x" * 1_000_001)


def test_options_must_be_boolean():
    with pytest.raises(SourceTransformError, match="booleans"):
        transform_luau_source("return 1", minify="yes")


def test_encodes_simple_strings_and_preserves_escaped_strings():
    output, stats = transform_luau_source('local a = "hello"\nlocal b = "line\\nnext"', encode_strings=True)
    assert 'string.char(104,101,108,108,111)' in output
    assert '"line\\nnext"' in output
    assert stats["stringsEncoded"] == 1
