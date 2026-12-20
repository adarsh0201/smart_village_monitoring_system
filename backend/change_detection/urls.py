"""URL routes for Phase 4 read-only change-detection metadata and summary APIs."""

from django.urls import path

from change_detection.phase4_views import (
    Phase4MetadataOverviewView,
    Phase4ReportMarkdownDownloadView,
    Phase4ReportMetadataView,
    Phase4ReportRegionalJsonDownloadView,
    Phase4ReportRegionsView,
    Phase4ReportVillagesCsvDownloadView,
    VillageDeltaMapView,
    VillageDeltaProbeView,
    VillagePhase4ReportView,
    VillagePhase4SummaryView,
    YearPairsRegistryView,
)

urlpatterns = [
    path("phase4/metadata/", Phase4MetadataOverviewView.as_view(), name="phase4-metadata-overview"),
    path("year-pairs/", YearPairsRegistryView.as_view(), name="year-pairs-registry"),
    path("phase4/reports/metadata/", Phase4ReportMetadataView.as_view(), name="phase4-report-metadata"),
    path("phase4/reports/regions/", Phase4ReportRegionsView.as_view(), name="phase4-report-regions"),
    path("phase4/reports/villages.csv", Phase4ReportVillagesCsvDownloadView.as_view(), name="phase4-report-villages-csv"),
    path("phase4/reports/regional.json", Phase4ReportRegionalJsonDownloadView.as_view(), name="phase4-report-regional-json"),
    path("phase4/reports/environmental-report.md", Phase4ReportMarkdownDownloadView.as_view(), name="phase4-report-markdown"),
    path("villages/<int:village_id>/phase4-summary/", VillagePhase4SummaryView.as_view(), name="village-phase4-summary"),
    path("villages/<int:village_id>/phase4-report/", VillagePhase4ReportView.as_view(), name="village-phase4-report"),
    path("villages/<int:village_id>/delta-map/", VillageDeltaMapView.as_view(), name="village-delta-map"),
    path("villages/<int:village_id>/delta-probe/", VillageDeltaProbeView.as_view(), name="village-delta-probe"),
]
