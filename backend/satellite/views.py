import json
from rest_framework import generics, status
from rest_framework.views import APIView
from rest_framework.response import Response
from django.http import HttpResponse
from django.shortcuts import get_object_or_404

from villages.models import Village
from .models import SatelliteScene, SpectralIndex
from .serializers import SatelliteSceneSerializer, SpectralIndexSerializer
from .services.search import search_sentinel2_scenes
from .services.ingestion import ingest_sentinel2_scene
from .services.indices import compute_scene_indices


class SatelliteSceneListView(generics.ListAPIView):
    """
    GET /api/satellite/scenes/
    List all ingested satellite scenes. Optional query param: ?village_id=<id>
    """
    serializer_class = SatelliteSceneSerializer

    def get_queryset(self):
        queryset = SatelliteScene.objects.all().prefetch_related('bands').select_related('village')
        village_id = self.request.query_params.get('village_id')
        if village_id:
            queryset = queryset.filter(village_id=village_id)
        return queryset.order_by('-acquisition_date')


class SatelliteSceneDetailView(generics.RetrieveAPIView):
    """
    GET /api/satellite/scenes/<id>/
    Retrieve metadata, spatial resolution, and band download links for a specific scene.
    """
    queryset = SatelliteScene.objects.all().prefetch_related('bands').select_related('village')
    serializer_class = SatelliteSceneSerializer
    lookup_field = 'pk'


class VillageSatelliteScenesView(generics.ListAPIView):
    """
    GET /api/villages/<village_id>/satellite-scenes/
    List all acquired satellite scenes for a specific village.
    """
    serializer_class = SatelliteSceneSerializer

    def get_queryset(self):
        village_id = self.kwargs.get('village_id')
        return SatelliteScene.objects.filter(village_id=village_id).prefetch_related('bands').select_related('village').order_by('-acquisition_date')


class SatelliteSearchView(APIView):
    """
    POST /api/satellite/search/
    Query real Sentinel-2 Level-2A STAC catalog for a village monitoring AOI.
    
    Payload:
    {
      "village_id": 1,
      "start_date": "2024-01-01",     # Optional (default: 60 days before end_date)
      "end_date": "2024-04-01",       # Optional (default: today)
      "max_cloud_cover": 20.0,        # Optional (default: 20%)
      "buffer_km": 2.5                # Optional (default: 2.5 km provisional buffer)
    }
    """
    def post(self, request, *args, **kwargs):
        village_id = request.data.get('village_id')
        if not village_id:
            return Response(
                {"error": "Field 'village_id' is required."},
                status=status.HTTP_400_BAD_REQUEST
            )

        village = get_object_or_404(Village, pk=village_id)
        start_date = request.data.get('start_date')
        end_date = request.data.get('end_date')
        max_cloud_cover = request.data.get('max_cloud_cover', 20.0)
        buffer_km = request.data.get('buffer_km', 2.5)

        try:
            results = search_sentinel2_scenes(
                village=village,
                start_date=start_date,
                end_date=end_date,
                max_cloud_cover=max_cloud_cover,
                limit=15,
                buffer_km=buffer_km
            )
            return Response(results, status=status.HTTP_200_OK)
        except Exception as exc:
            return Response(
                {"error": f"Satellite search failed: {str(exc)}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class SatelliteDownloadView(APIView):
    """
    POST /api/satellite/download/
    Window-clip and ingest Sentinel-2 spectral bands for the village monitoring AOI.
    
    Payload:
    {
      "village_id": 1,
      "scene_id": "S2B_43RCH_20240322_0_L2A",
      "buffer_km": 2.5,               # Optional (default: 2.5 km)
      "force_refresh": false          # Optional
    }
    """
    def post(self, request, *args, **kwargs):
        village_id = request.data.get('village_id')
        scene_id = request.data.get('scene_id')

        if not village_id or not scene_id:
            return Response(
                {"error": "Both 'village_id' and 'scene_id' are required."},
                status=status.HTTP_400_BAD_REQUEST
            )

        village = get_object_or_404(Village, pk=village_id)
        buffer_km = request.data.get('buffer_km', 2.5)
        force_refresh = request.data.get('force_refresh', False)

        try:
            res = ingest_sentinel2_scene(
                village=village,
                scene_id=scene_id,
                buffer_km=buffer_km,
                force_refresh=force_refresh
            )
            serializer = SatelliteSceneSerializer(res["scene"], context={'request': request})
            return Response({
                "message": res["message"],
                "cached": res.get("cached", False),
                "scene": serializer.data,
            }, status=status.HTTP_201_CREATED if not res.get("cached") else status.HTTP_200_OK)
        except Exception as exc:
            return Response(
                {"error": f"Satellite ingestion failed: {str(exc)}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class SceneIndicesListView(generics.ListAPIView):
    """
    GET /api/satellite/scenes/<pk>/indices/
    List all computed spectral indices for a specific satellite scene.
    """
    serializer_class = SpectralIndexSerializer

    def get_queryset(self):
        scene_id = self.kwargs.get('pk')
        scene = get_object_or_404(SatelliteScene, pk=scene_id)
        return SpectralIndex.objects.filter(scene=scene).order_by('index_type')


class ComputeSceneIndicesView(APIView):
    """
    POST /api/satellite/scenes/<pk>/compute-indices/
    Compute all four spectral indices (NDVI, NDWI, SAVI, MNDWI) for a Sentinel-2 scene.
    
    Optional JSON payload:
    {
      "mask_clouds": true,     # Default: true
      "overwrite": false       # Default: false (idempotent; returns existing if already computed)
    }
    """
    def post(self, request, pk, *args, **kwargs):
        scene = get_object_or_404(SatelliteScene, pk=pk)
        mask_clouds = request.data.get('mask_clouds', True)
        overwrite = request.data.get('overwrite', False)

        try:
            result = compute_scene_indices(scene, mask_clouds=mask_clouds, overwrite=overwrite)
            indices = SpectralIndex.objects.filter(scene=scene).order_by('index_type')
            serializer = SpectralIndexSerializer(indices, many=True, context={'request': request})
            return Response({
                "success": True,
                "message": result.get("message", f"Indices computed for scene {scene.scene_id}."),
                "scene_id": scene.scene_id,
                "village_id": scene.village_id,
                "village_name": scene.village.name,
                "cached": result.get("cached", False),
                "indices": serializer.data,
            }, status=status.HTTP_200_OK)
        except Exception as exc:
            return Response(
                {"error": f"Index computation failed: {str(exc)}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class VillageEnvironmentLayersView(APIView):
    """
    GET /api/satellite/villages/<village_id>/environment-layers/
    Read-only inventory of single-period environmental raster availability,
    observation dates, display ranges, and polygon-masked interior statistics
    for NDVI, NDWI, Sentinel-1 VV, Sentinel-1 VH, and Land Cover.
    """
    def get(self, request, village_id, *args, **kwargs):
        from satellite.services.environment_raster_renderer import (
            EnvironmentRasterError,
            InvalidEnvironmentModelError,
            get_village_environment_layers_summary,
        )

        village = get_object_or_404(Village, pk=village_id)
        scene_id = request.query_params.get('scene_id') or None
        model_id = request.query_params.get('model') or None
        try:
            payload = get_village_environment_layers_summary(village, scene_id=scene_id, model_id=model_id)
            return Response(payload, status=status.HTTP_200_OK)
        except InvalidEnvironmentModelError as exc:
            return Response({"error": str(exc), "model_id": model_id}, status=status.HTTP_400_BAD_REQUEST)
        except EnvironmentRasterError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class VillageEnvironmentRasterView(APIView):
    """
    GET /api/satellite/villages/<village_id>/environment-raster/?layer=ndvi&scene_id=&opacity=0.85
    Read-only boundary-clipped RGBA PNG overlay in EPSG:3857 for Leaflet ImageOverlay.
    """
    def get(self, request, village_id, *args, **kwargs):
        import json
        from django.http import HttpResponse
        from satellite.services.environment_raster_renderer import (
            DEFAULT_OPACITY,
            EnvironmentLayerUnavailableError,
            EnvironmentRasterError,
            InvalidEnvironmentModelError,
            SUPPORTED_ENV_LAYERS,
            render_village_environment_layer,
        )

        village = get_object_or_404(Village, pk=village_id)
        layer_id = (request.query_params.get('layer') or '').strip().lower()
        if layer_id not in SUPPORTED_ENV_LAYERS:
            return Response(
                {
                    "error": f"Invalid layer '{layer_id}'. Supported layers: {', '.join(SUPPORTED_ENV_LAYERS)}."
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        scene_id = request.query_params.get('scene_id') or None
        model_id = request.query_params.get('model') or None
        class_id_raw = request.query_params.get('class_id')
        highlight_class_id = None
        if class_id_raw is not None and class_id_raw != '':
            try:
                highlight_class_id = int(class_id_raw)
            except ValueError:
                return Response(
                    {"error": "class_id must be an integer."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        opacity_raw = request.query_params.get('opacity')
        opacity = DEFAULT_OPACITY
        if opacity_raw is not None:
            try:
                opacity = float(opacity_raw)
                if not (0.0 <= opacity <= 1.0):
                    raise ValueError("opacity must be between 0 and 1")
            except ValueError:
                return Response(
                    {"error": "opacity must be a number between 0.0 and 1.0."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        try:
            rendered = render_village_environment_layer(
                village=village,
                layer_id=layer_id,
                scene_id=scene_id,
                opacity=opacity,
                highlight_class_id=highlight_class_id,
                model_id=model_id,
            )
        except InvalidEnvironmentModelError as exc:
            return Response({"error": str(exc), "model_id": model_id}, status=status.HTTP_400_BAD_REQUEST)
        except EnvironmentLayerUnavailableError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_404_NOT_FOUND)
        except EnvironmentRasterError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        response = HttpResponse(rendered.png_bytes, content_type="image/png")
        response["Cache-Control"] = "public, max-age=300"
        response["X-Leaflet-Bounds"] = json.dumps(rendered.bounds_wgs84_leaflet)
        response["X-Layer-Id"] = rendered.layer_id
        response["X-Source-CRS"] = rendered.source_crs
        response["X-Rendering-CRS"] = rendered.rendering_crs
        response["X-Observation-Date"] = rendered.observation_date or ""
        response["X-Units"] = rendered.unit
        response["X-Display-Min"] = "" if rendered.display_min is None else str(rendered.display_min)
        response["X-Display-Max"] = "" if rendered.display_max is None else str(rendered.display_max)
        if rendered.model_id:
            response["X-Model-Id"] = rendered.model_id
        response["Access-Control-Expose-Headers"] = (
            "X-Leaflet-Bounds, X-Layer-Id, X-Source-CRS, X-Rendering-CRS, "
            "X-Observation-Date, X-Units, X-Display-Min, X-Display-Max, X-Model-Id"
        )
        return response


class VillageObservationInventoryView(APIView):
    """GET /api/satellite/villages/<int:village_id>/observations/"""

    def get(self, request, village_id):
        from satellite.services.observation_comparison import (
            InvalidComparisonRequestError,
            _sanitize_observations,
            get_village_sentinel2_observations,
        )

        try:
            inv = get_village_sentinel2_observations(village_id)
        except InvalidComparisonRequestError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_404_NOT_FOUND)

        return Response(
            {**inv, "observations": _sanitize_observations(inv["observations"])},
            status=status.HTTP_200_OK,
        )


class VillageObservationCompareView(APIView):
    """GET /api/satellite/villages/<int:village_id>/compare/?from_obs=<id>&to_obs=<id>"""

    def get(self, request, village_id):
        from satellite.services.observation_comparison import (
            InvalidComparisonRequestError,
            ObservationUnavailableError,
            compare_village_observations,
        )

        from_obs = request.query_params.get("from_obs", "").strip()
        to_obs = request.query_params.get("to_obs", "").strip()
        try:
            result = compare_village_observations(village_id, from_obs, to_obs)
        except InvalidComparisonRequestError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except ObservationUnavailableError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_409_CONFLICT)

        return Response(result, status=status.HTTP_200_OK)


class VillageObservationCompareMapView(APIView):
    """GET /api/satellite/villages/<int:village_id>/compare-map/"""

    def get(self, request, village_id):
        from satellite.services.observation_comparison import (
            InvalidComparisonRequestError,
            ObservationUnavailableError,
            render_comparison_layer_png,
        )

        from_obs = request.query_params.get("from_obs", "").strip()
        to_obs = request.query_params.get("to_obs", "").strip()
        index_type = request.query_params.get("index", "ndvi").strip().lower()
        mode = request.query_params.get("mode", "difference").strip().lower()
        highlight = request.query_params.get("highlight")
        opacity_raw = request.query_params.get("opacity", "0.85")
        try:
            opacity = float(opacity_raw)
            if not (0.0 <= opacity <= 1.0):
                raise ValueError()
        except ValueError:
            return Response({"error": "opacity must be between 0.0 and 1.0."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            rendered = render_comparison_layer_png(
                village_id=village_id,
                from_obs_id=from_obs,
                to_obs_id=to_obs,
                index_type=index_type,
                mode=mode,
                opacity=opacity,
                highlight=highlight,
            )
        except InvalidComparisonRequestError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except ObservationUnavailableError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_409_CONFLICT)

        resp = HttpResponse(rendered["png_bytes"], content_type="image/png")
        resp["Cache-Control"] = "public, max-age=300"
        resp["X-Bounds-Wgs84"] = json.dumps(rendered["bounds_wgs84"])
        resp["X-Valid-Pixels"] = str(rendered["valid_pixels"])
        resp["X-Width"] = str(rendered["width"])
        resp["X-Height"] = str(rendered["height"])
        resp["Access-Control-Expose-Headers"] = "X-Bounds-Wgs84, X-Valid-Pixels, X-Width, X-Height"
        return resp


class VillageObservationCompareProbeView(APIView):
    """GET /api/satellite/villages/<int:village_id>/compare-probe/"""

    def get(self, request, village_id):
        from satellite.services.observation_comparison import (
            InvalidComparisonRequestError,
            ObservationUnavailableError,
            probe_comparison_pixel,
        )

        from_obs = request.query_params.get("from_obs", "").strip()
        to_obs = request.query_params.get("to_obs", "").strip()
        index_type = request.query_params.get("index", "ndvi").strip().lower()
        try:
            lat = float(request.query_params.get("lat"))
            lon = float(request.query_params.get("lon"))
        except (TypeError, ValueError):
            return Response({"error": "Valid lat and lon parameters are required."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            probe = probe_comparison_pixel(village_id, from_obs, to_obs, index_type, lat, lon)
        except InvalidComparisonRequestError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except ObservationUnavailableError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_409_CONFLICT)

        return Response(probe, status=status.HTTP_200_OK)


class VillageObservationCompareExportView(APIView):
    """GET /api/satellite/villages/<int:village_id>/compare-export/?export_format=csv|json"""

    def get(self, request, village_id):
        from satellite.services.observation_comparison import (
            InvalidComparisonRequestError,
            ObservationUnavailableError,
            compare_village_observations,
            export_comparison_csv,
        )

        from_obs = request.query_params.get("from_obs", "").strip()
        to_obs = request.query_params.get("to_obs", "").strip()
        fmt = request.query_params.get("export_format", "csv").strip().lower()

        try:
            comp = compare_village_observations(village_id, from_obs, to_obs)
        except InvalidComparisonRequestError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except ObservationUnavailableError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_409_CONFLICT)

        if fmt == "json":
            resp = HttpResponse(json.dumps(comp, indent=2), content_type="application/json; charset=utf-8")
            resp["Content-Disposition"] = f'attachment; filename="village_{village_id}_observation_comparison.json"'
        else:
            csv_text = export_comparison_csv(comp)
            resp = HttpResponse(csv_text, content_type="text/csv; charset=utf-8")
            resp["Content-Disposition"] = f'attachment; filename="village_{village_id}_observation_comparison.csv"'
        resp["X-Content-Type-Options"] = "nosniff"
        return resp



