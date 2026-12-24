"""Bounded user-file reads and shared CLI option validation."""
import os
import re
import stat


def read_small_text(path, limit, label):
    """Open without waiting on a FIFO; check and bound the same file descriptor."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            entry = os.fstat(stream.fileno())
            if not stat.S_ISREG(entry.st_mode):
                raise ValueError(label + " file must be a regular file")
            if entry.st_size > limit:
                raise ValueError(label + " file is too large")
            data = stream.read(limit + 1)
    except (OSError, TypeError):
        raise ValueError(label + " file is not readable") from None
    if len(data) > limit:
        raise ValueError(label + " file is too large")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError(label + " file must be UTF-8 text") from None


class FlagValueError(ValueError):
    """A valueless option was written as --flag=value; callers reject it before running anything."""


def no_value_flag(head, separator):
    """Accept a switch only in its bare form; --flag=false must not silently mean --flag."""
    if separator:
        raise FlagValueError("{} does not take a value; use it without =value".format(head))


def reject_flag_values(tokens, switches):
    """Reject --switch=value anywhere in the list, before any help output or execution."""
    for token in tokens:
        head, separator, _ = token.partition("=")
        if head in switches:
            no_value_flag(head, separator)


def option_value(value, flag, allow_empty=False, allow_blank=False):
    if allow_blank and isinstance(value, str) and not value.strip():
        # Blank region opt-in: the shared resolver normalizes it, but never a flag value.
        return value
    if allow_empty and value == "":
        return value
    if not isinstance(value, str) or not value.strip():
        raise ValueError("empty value for " + flag)
    if value.startswith("--"):
        raise ValueError("option value must not start with --: " + flag)
    return value


def read_option(tokens, index, allow_empty=False, allow_blank=False):
    """Read one valued option, including --flag=value, and return the next index."""
    head, separator, value = tokens[index].partition("=")
    if not separator:
        index += 1
        if index == len(tokens):
            raise ValueError("missing value for " + head)
        value = tokens[index]
    return head, option_value(value, head, allow_empty, allow_blank), index + 1


def positive_seconds(value):
    if not re.fullmatch(r"[1-9][0-9]{0,9}", str(value)) or int(value) > 2147483647:
        raise ValueError("--timeout must be a positive integer of seconds")
    return int(value)


def validate_scope(scope):
    for key in ("profile", "region"):
        option_value(scope.get(key), "--" + key)
    if "timeout" in scope:
        positive_seconds(scope["timeout"])
