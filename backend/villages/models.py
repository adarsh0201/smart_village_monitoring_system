from django.contrib.gis.db import models
from django.core.validators import MinValueValidator
from django.db.models import Q


class Village(models.Model):
    """
    Spatial data model for rural ground monitoring units (villages)
    in Rajasthan, integrated with satellite observation and GIS datasets.
    """
    name = models.CharField(
        max_length=150,
        db_index=True,
        help_text="Official or recognized village name"
    )
    district = models.CharField(
        max_length=100,
        db_index=True,
        help_text="Administrative district within Rajasthan"
    )
    state = models.CharField(
        max_length=100,
        default='Rajasthan',
        db_index=True,
        help_text="State name (default: Rajasthan)"
    )
    subdistrict = models.CharField(
        max_length=100,
        blank=True,
        default='',
        db_index=True,
        help_text="Subdistrict / Tehsil / Block name"
    )
    lgd_code = models.CharField(
        max_length=32,
        blank=True,
        null=True,
        db_index=True,
        help_text="Official LGD village code (null when unverified; not inferred from Census vlcode)"
    )
    census_village_code = models.CharField(
        max_length=32,
        blank=True,
        null=True,
        db_index=True,
        help_text="Official Census 2011 village code (vlcode) with leading zeros preserved"
    )
    source_identifier_namespace = models.CharField(
        max_length=64,
        blank=True,
        default='',
        help_text="Namespace of external administrative identifier (e.g., census_2011_vlcode)"
    )
    boundary_source = models.CharField(
        max_length=120,
        blank=True,
        default='',
        help_text="Authoritative source of boundary geometry"
    )
    boundary_version = models.CharField(
        max_length=50,
        blank=True,
        default='',
        help_text="Version or vintage of boundary dataset"
    )
    registry_status = models.CharField(
        max_length=32,
        default='unverified',
        db_index=True,
        choices=[
            ('verified', 'Verified'),
            ('pending_review', 'Pending Review'),
            ('duplicate_flagged', 'Duplicate Flagged'),
            ('unverified', 'Unverified'),
        ],
        help_text="Administrative registry verification status"
    )
    monitoring_area_category = models.CharField(
        max_length=40,
        default='unverified_village_analysis_area',
        db_index=True,
        choices=[
            ('verified_administrative_village', 'Verified Administrative Village'),
            ('unverified_village_analysis_area', 'Unverified Village Analysis Area'),
            ('special_monitoring_area', 'Special Monitoring Area'),
        ],
        help_text="Distinguishes verified administrative villages from unverified or special monitoring areas"
    )
    monitoring_status = models.CharField(
        max_length=32,
        default='idle',
        db_index=True,
        choices=[
            ('idle', 'Idle'),
            ('scheduled', 'Scheduled'),
            ('processing', 'Processing'),
            ('completed', 'Completed'),
            ('failed', 'Failed'),
        ],
        help_text="Automated satellite monitoring pipeline status"
    )
    last_monitored_at = models.DateTimeField(
        blank=True,
        null=True,
        help_text="Timestamp of last automated monitoring run"
    )
    location = models.PointField(
        srid=4326,
        help_text="Representative geographic coordinates (EPSG:4326 Point: Longitude, Latitude)"
    )
    boundary = models.MultiPolygonField(
        srid=4326,
        blank=True,
        null=True,
        help_text="Administrative boundary multipolygon (EPSG:4326)"
    )
    area_hectares = models.FloatField(
        blank=True,
        null=True,
        validators=[MinValueValidator(0.0)],
        help_text="Total land area in hectares"
    )
    population = models.PositiveIntegerField(
        blank=True,
        null=True,
        help_text="Latest official census or estimated population"
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
        help_text="Timestamp when record was created"
    )
    updated_at = models.DateTimeField(
        auto_now=True,
        help_text="Timestamp when record was last updated"
    )

    class Meta:
        db_table = 'villages'
        verbose_name = 'Village'
        verbose_name_plural = 'Villages'
        ordering = ['name']
        indexes = [
            models.Index(fields=['district', 'name'], name='idx_village_dist_name'),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['name', 'district', 'state'],
                name='unique_village_district_state'
            ),
            models.UniqueConstraint(
                fields=['lgd_code'],
                condition=Q(lgd_code__isnull=False) & ~Q(lgd_code=''),
                name='unique_non_empty_lgd_code'
            ),
            models.UniqueConstraint(
                fields=['census_village_code'],
                condition=Q(census_village_code__isnull=False) & ~Q(census_village_code=''),
                name='unique_non_empty_census_village_code'
            ),
        ]

    def __str__(self):
        return f"{self.name} ({self.district}, {self.state})"

    @property
    def latitude(self):
        return self.location.y if self.location else None

    @property
    def longitude(self):
        return self.location.x if self.location else None


class RegistryImportLog(models.Model):
    """
    Audit log for incremental state-wise village registry imports.
    Tracks source provenance, completeness metrics, and duplicate counts.
    """
    source_organization = models.CharField(max_length=150, blank=True, default='')
    dataset_name = models.CharField(max_length=200)
    source_url = models.CharField(max_length=500, blank=True, default='')
    dataset_version = models.CharField(max_length=64, blank=True, default='')
    target_state = models.CharField(max_length=100, blank=True, default='')
    downloaded_at = models.DateTimeField(null=True, blank=True)
    imported_at = models.DateTimeField(auto_now_add=True)
    total_source_records = models.IntegerField(default=0)
    imported_records = models.IntegerField(default=0)
    updated_records = models.IntegerField(default=0)
    pending_review = models.IntegerField(default=0)
    duplicates = models.IntegerField(default=0)
    rejected_records = models.IntegerField(default=0)
    missing_geometry = models.IntegerField(default=0)
    missing_lgd_codes = models.IntegerField(default=0)
    notes = models.TextField(blank=True, default='')

    class Meta:
        db_table = 'village_registry_import_logs'
        ordering = ['-imported_at']

    def __str__(self):
        return f"{self.dataset_name} ({self.target_state or 'All'}) - {self.imported_records}/{self.total_source_records}"
