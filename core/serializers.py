from collections.abc import Mapping

from rest_framework import serializers


class StrictFieldsMixin:
    """Reject unknown input keys instead of silently ignoring them, so a client
    sending e.g. {"is_active": false} to the wrong endpoint gets a clear error."""

    def to_internal_value(self, data):
        if isinstance(data, Mapping):
            unknown = sorted(set(data) - set(self.fields))
            if unknown:
                raise serializers.ValidationError({key: ["Unknown field."] for key in unknown})
        return super().to_internal_value(data)
