from django.urls import path
from .views import (
    ProductListView,
    ProductCategoryListView,
    ProductDetailView,
    WarehouseListView,
    ProductCategoryDetailView,
    PriceListBulkImportAPIView,
    ParsePriceListPdfAPIView,
    PriceListJobCreateAPIView,
    PriceListJobDetailAPIView,
    PriceListJobCommitAPIView,
    BulkBrandDiscountUpdateAPIView,
    CombineInventoryItemsAPIView,
    ProductHistoryAPIView,
    InventoryItemAnalyticsAPIView,
    BulkUpdateMinStockAPIView
)
from .manufacturing_views import (
    BOMDetailView,
    BOMListCreateView,
    ManufacturingJournalCancelView,
    ManufacturingJournalDetailView,
    ManufacturingJournalListCreateView,
)

urlpatterns = [
    path('products/<uuid:company_id>/', ProductListView.as_view(), name='product_list'),
    path('products/<uuid:company_id>/<uuid:product_id>/', ProductDetailView.as_view(), name='product_detail'),
    path('products/<uuid:company_id>/<uuid:product_id>/history/', ProductHistoryAPIView.as_view(), name='product_history'),
    path('analytics/<uuid:company_id>/', InventoryItemAnalyticsAPIView.as_view(), name='inventory_analytics'),
    path('bulk-min-stock/<uuid:company_id>/', BulkUpdateMinStockAPIView.as_view(), name='bulk_min_stock'),
    path('categories/<uuid:company_id>/', ProductCategoryListView.as_view(), name='category_list'),
    path('categories/<uuid:company_id>/<uuid:category_id>/', ProductCategoryDetailView.as_view(), name='category_detail'),
    path('warehouses/<uuid:company_id>/', WarehouseListView.as_view(), name='warehouse_list'),
    path('brand-discount-update/<uuid:company_id>/', BulkBrandDiscountUpdateAPIView.as_view(), name='brand_discount_update'),
    path('price-list-import/<uuid:company_id>/', PriceListBulkImportAPIView.as_view(), name='price_list_bulk_import'),
    path('parse-price-list-pdf/<uuid:company_id>/', ParsePriceListPdfAPIView.as_view(), name='parse_price_list_pdf'),
    path('price-list-jobs/<uuid:company_id>/', PriceListJobCreateAPIView.as_view(), name='price_list_job_create'),
    path('price-list-jobs/<uuid:company_id>/<uuid:job_id>/', PriceListJobDetailAPIView.as_view(), name='price_list_job_detail'),
    path('price-list-jobs/<uuid:company_id>/<uuid:job_id>/commit/', PriceListJobCommitAPIView.as_view(), name='price_list_job_commit'),
    path('combine-items/<uuid:company_id>/', CombineInventoryItemsAPIView.as_view(), name='combine_inventory_items'),
    path('boms/<uuid:company_id>/', BOMListCreateView.as_view(), name='bom_list_create'),
    path('boms/<uuid:company_id>/<uuid:bom_id>/', BOMDetailView.as_view(), name='bom_detail'),
    path('manufacturing/<uuid:company_id>/', ManufacturingJournalListCreateView.as_view(), name='manufacturing_list_create'),
    path('manufacturing/<uuid:company_id>/<uuid:journal_id>/', ManufacturingJournalDetailView.as_view(), name='manufacturing_detail'),
    path('manufacturing/<uuid:company_id>/<uuid:journal_id>/cancel/', ManufacturingJournalCancelView.as_view(), name='manufacturing_cancel'),
]
