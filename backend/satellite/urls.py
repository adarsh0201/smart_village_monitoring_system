from django.urls import path
from . import views

urlpatterns = [
    path('scenes/', views.SatelliteSceneListView.as_view(), name='satellite-scene-list'),
    path('scenes/<int:pk>/', views.SatelliteSceneDetailView.as_view(), name='satellite-scene-detail'),
    path('scenes/<int:pk>/indices/', views.SceneIndicesListView.as_view(), name='scene-indices-list'),
    path('scenes/<int:pk>/compute-indices/', views.ComputeSceneIndicesView.as_view(), name='scene-compute-indices'),
    path('search/', views.SatelliteSearchView.as_view(), name='satellite-search'),
    path('download/', views.SatelliteDownloadView.as_view(), name='satellite-download'),
    path('villages/<int:village_id>/satellite-scenes/', views.VillageSatelliteScenesView.as_view(), name='village-satellite-scenes'),
    path('villages/<int:village_id>/environment-layers/', views.VillageEnvironmentLayersView.as_view(), name='village-environment-layers'),
    path('villages/<int:village_id>/environment-raster/', views.VillageEnvironmentRasterView.as_view(), name='village-environment-raster'),
    path('villages/<int:village_id>/observations/', views.VillageObservationInventoryView.as_view(), name='village-observations'),
    path('villages/<int:village_id>/compare/', views.VillageObservationCompareView.as_view(), name='village-observation-compare'),
    path('villages/<int:village_id>/compare-map/', views.VillageObservationCompareMapView.as_view(), name='village-observation-compare-map'),
    path('villages/<int:village_id>/compare-probe/', views.VillageObservationCompareProbeView.as_view(), name='village-observation-compare-probe'),
    path('villages/<int:village_id>/compare-export/', views.VillageObservationCompareExportView.as_view(), name='village-observation-compare-export'),
]

