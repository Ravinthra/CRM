"""Abstract base models for Phase 0 scaffold.

Concrete tenant and business models begin in Phase 1 (Companies, Roles, Permissions, Users).
"""

import uuid

from django.db import models


class TimeStampedModel(models.Model):
    """Abstract UUID primary-key and timestamp mixin."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class TenantScopedMixin(TimeStampedModel):
    """Abstract contract for tenant-owned models starting in Phase 1.

    Subclasses in Phase 1+ bind an explicit non-null ForeignKey `company` (`company_id` column)
    to `tenants.Company` and use tenant-filtered managers so cross-company queries are prevented.
    """

    class Meta:
        abstract = True
