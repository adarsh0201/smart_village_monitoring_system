from rest_framework import serializers
from django.conf import settings
from .models import SatelliteScene, SatelliteBand, SpectralIndex


class SatelliteBandSerializer(serializers.ModelSerializer):
    download_url = serializers.SerializerMethodField()
    file_size_formatted = serializers.SerializerMethodField()

    class Meta:
        model = SatelliteBand
        fields = [
            'id',
            'band_name',
            'file_path',
            'download_url',
            'resolution',
            'crs',
            'width',
            'height',
            'file_size',
            'file_size_formatted',
            'created_at',
        ]

    def get_download_url(self, obj):
        request = self.context.get('request')
        url = settings.MEDIA_URL + obj.file_path.lstrip('/')
        if request:
            return request.build_absolute_uri(url)
        return f"http://127.0.0.1:8001/{url.lstrip('/')}"

    def get_file_size_formatted(self, obj):
        if not obj.file_size:
            return "0 B"
        size_kb = obj.file_size / 1024.0
        if size_kb > 1024.0:
            return f"{size_kb / 1024.0:.2f} MB"
        return f"{size_kb:.1f} KB"


class SpectralIndexSerializer(serializers.ModelSerializer):
    download_url = serializers.SerializerMethodField()
    png_url = serializers.SerializerMethodField()

    class Meta:
        model = SpectralIndex
        fields = [
            'id',
            'scene',
            'index_type',
            'file_path',
            'download_url',
            'png_path',
            'png_url',
            'resolution',
            'crs',
            'min_value',
            'max_value',
            'mean',
            'median',
            'std_dev',
            'valid_pixel_count',
            'total_pixel_count',
            'cloud_masked',
            'cloud_pixel_count',
            'status',
            'error_message',
            'parameters',
            'created_at',
            'updated_at',
        ]

    def get_download_url(self, obj):
        request = self.context.get('request')
        url = settings.MEDIA_URL + obj.file_path.lstrip('/')
        if request:
            return request.build_absolute_uri(url)
        return f"http://127.0.0.1:8001/{url.lstrip('/')}"

    def get_png_url(self, obj):
        if not obj.png_path:
            return None
        request = self.context.get('request')
        url = settings.MEDIA_URL + obj.png_path.lstrip('/')
        if request:
            return request.build_absolute_uri(url)
        return f"http://127.0.0.1:8001/{url.lstrip('/')}"


class SatelliteSceneSerializer(serializers.ModelSerializer):
    village_name = serializers.CharField(source='village.name', read_only=True)
    district = serializers.CharField(source='village.district', read_only=True)
    bands = SatelliteBandSerializer(many=True, read_only=True)
    bands_count = serializers.IntegerField(source='bands.count', read_only=True)
    indices = SpectralIndexSerializer(many=True, read_only=True)
    indices_count = serializers.IntegerField(source='indices.count', read_only=True)
    optical_quality_summary = serializers.SerializerMethodField()

    class Meta:
        model = SatelliteScene
        fields = [
            'id',
            'village',
            'village_name',
            'district',
            'provider',
            'collection',
            'scene_id',
            'acquisition_date',
            'cloud_cover',
            'aoi_cloud_cover',
            'processing_level',
            'source_url',
            'is_provisional_aoi',
            'status',
            'error_message',
            'bands_count',
            'bands',
            'indices_count',
            'indices',
            'optical_quality_summary',
            'created_at',
            'updated_at',
        ]

    def get_optical_quality_summary(self, obj):
        is_s2 = obj.collection == 'sentinel-2-l2a' or str(obj.scene_id).upper().startswith('S2')
        if not is_s2:
            return None

        if obj.status == 'failed':
            return {
                'quality_status': 'acquisition_failed',
                'aoi_cloud_cover': obj.aoi_cloud_cover,
                'scene_cloud_cover': obj.cloud_cover,
                'valid_optical_coverage_pct': 0.0,
                'ndvi_available': False,
                'ndwi_available': False,
            }
        if obj.status in ('discovered', 'downloading'):
            return {
                'quality_status': 'acquisition_pending',
                'aoi_cloud_cover': obj.aoi_cloud_cover,
                'scene_cloud_cover': obj.cloud_cover,
                'valid_optical_coverage_pct': None,
                'ndvi_available': False,
                'ndwi_available': False,
            }

        indices = list(obj.indices.all())
        by_type = {idx.index_type: idx for idx in indices}
        ndvi_idx = by_type.get('NDVI')
        ndwi_idx = by_type.get('NDWI')

        valid_cov_pct = None
        if ndvi_idx and ndvi_idx.total_pixel_count:
            valid_cov_pct = round(ndvi_idx.valid_pixel_count / ndvi_idx.total_pixel_count * 100.0, 2)
        elif obj.aoi_cloud_cover is not None:
            valid_cov_pct = round(max(0.0, 100.0 - float(obj.aoi_cloud_cover)), 2)

        if valid_cov_pct is None:
            q_status = 'available_validated' if obj.status == 'completed' else 'acquisition_pending'
        elif valid_cov_pct >= 80.0:
            q_status = 'available_validated'
        elif valid_cov_pct >= 20.0:
            q_status = 'partially_cloudy'
        else:
            q_status = 'optical_insufficient'

        return {
            'quality_status': q_status,
            'aoi_cloud_cover': obj.aoi_cloud_cover,
            'scene_cloud_cover': obj.cloud_cover,
            'valid_optical_coverage_pct': valid_cov_pct,
            'ndvi_available': bool(ndvi_idx and ndvi_idx.status == 'completed'),
            'ndwi_available': bool(ndwi_idx and ndwi_idx.status == 'completed'),
        }

