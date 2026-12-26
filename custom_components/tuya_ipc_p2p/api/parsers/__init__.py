"""Parsers that turn the devices of the SDK into models."""

from .camera_config_parser import parse_camera_config
from .camera_state_parser import parse_camera_state

__all__ = ["parse_camera_config", "parse_camera_state"]
