from decimal import Decimal
from django.db import transaction
from apps.common.money import to_decimal
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from .models import Product, ProductCategory
from apps.companies.models import Company
from apps.accounts.permissions import IsCompanyMember, CanManageInventory

class ProductCategoryListView(APIView):
    def get_permissions(self):
        if self.request.method in ['GET', 'HEAD', 'OPTIONS']:
            return [IsAuthenticated(), IsCompanyMember()]
        return [IsAuthenticated(), CanManageInventory()]
    
    def get(self, request, company_id):
        try:
            from django.db.models import F, Sum, Count, Case, When, ExpressionWrapper, DecimalField
            from decimal import Decimal
            company = Company.objects.get(id=company_id, users__user=request.user)
            categories = ProductCategory.objects.filter(company=company).order_by('name')
            
            stock_val_expr = ExpressionWrapper(F('stock_quantity') * F('purchase_price'), output_field=DecimalField(max_digits=15, decimal_places=2))
            retail_val_expr = ExpressionWrapper(F('stock_quantity') * F('selling_price'), output_field=DecimalField(max_digits=15, decimal_places=2))
            
            prods_qs = Product.objects.filter(company=company, is_active=True)
            cat_stats = prods_qs.values('category_id').annotate(
                item_count=Count('id'),
                stock_qty=Sum(Case(When(stock_quantity__gt=0, then=F('stock_quantity')), default=Decimal('0.00'), output_field=DecimalField(max_digits=15, decimal_places=2))),
                stock_val=Sum(Case(When(stock_quantity__gt=0, then=stock_val_expr), default=Decimal('0.00'), output_field=DecimalField(max_digits=15, decimal_places=2))),
                retail_val=Sum(Case(When(stock_quantity__gt=0, then=retail_val_expr), default=Decimal('0.00'), output_field=DecimalField(max_digits=15, decimal_places=2))),
            )
            cat_stats_map = {row['category_id']: row for row in cat_stats}
            
            data = []
            overall_stock_value = Decimal('0.00')
            overall_retail_value = Decimal('0.00')
            overall_stock_qty = Decimal('0.00')
            overall_items_count = 0
            
            for c in categories:
                stats = cat_stats_map.get(c.id, {
                    'item_count': 0,
                    'stock_qty': Decimal('0.00'),
                    'stock_val': Decimal('0.00'),
                    'retail_val': Decimal('0.00'),
                })
                cat_stock_val = stats['stock_val'] or Decimal('0.00')
                cat_retail_val = stats['retail_val'] or Decimal('0.00')
                cat_stock_qty = stats['stock_qty'] or Decimal('0.00')
                item_count = stats['item_count'] or 0
                
                overall_stock_value += cat_stock_val
                overall_retail_value += cat_retail_val
                overall_stock_qty += cat_stock_qty
                overall_items_count += item_count
                
                data.append({
                    "id": str(c.id), 
                    "name": c.name,
                    "hsn_code": c.hsn_code or "",
                    "gst_rate": str(c.gst_rate),
                    "item_count": item_count,
                    "stock_quantity": str(cat_stock_qty),
                    "stock_value": str(cat_stock_val),
                    "retail_value": str(cat_retail_val),
                })
                
            # Also account for unassigned products
            unassigned_stats = cat_stats_map.get(None)
            if unassigned_stats:
                overall_stock_value += unassigned_stats['stock_val'] or Decimal('0.00')
                overall_retail_value += unassigned_stats['retail_val'] or Decimal('0.00')
                overall_stock_qty += unassigned_stats['stock_qty'] or Decimal('0.00')
                overall_items_count += unassigned_stats['item_count'] or 0

            return Response({
                "success": True, 
                "data": data,
                "summary": {
                    "total_stock_value": str(overall_stock_value),
                    "total_retail_value": str(overall_retail_value),
                    "total_stock_quantity": str(overall_stock_qty),
                    "total_items": overall_items_count,
                    "total_categories": categories.count(),
                }
            })
        except Exception as e:
            return Response({"success": False, "error": str(e)}, status=400)
            
    def post(self, request, company_id):
        try:
            company = Company.objects.get(id=company_id, users__user=request.user)
            d = request.data
            
            from apps.ledgers.models import Ledger
            sales_ledger = None
            purchase_ledger = None
            if d.get('sales_ledger_id'):
                sales_ledger = Ledger.objects.get(id=d['sales_ledger_id'], company=company)
            if d.get('purchase_ledger_id'):
                purchase_ledger = Ledger.objects.get(id=d['purchase_ledger_id'], company=company)

            cat_name = str(d.get('name') or '').strip()
            if not cat_name:
                return Response({"success": False, "error": "Category name is required."}, status=400)

            # Prevent duplicate key constraint error: look up existing category first
            category = ProductCategory.objects.filter(company=company, name__iexact=cat_name).first()
            if not category:
                try:
                    category = ProductCategory.objects.create(
                        company=company,
                        name=cat_name,
                        hsn_code=d.get('hsn_code', ''),
                        gst_rate=d.get('gst_rate', 18.00),
                        sales_ledger=sales_ledger,
                        purchase_ledger=purchase_ledger
                    )
                except Exception:
                    # In case of concurrent creation or case-insensitive collisions, fallback to existing
                    category = ProductCategory.objects.filter(company=company, name__iexact=cat_name).first()
                    if not category:
                        raise
            else:
                updated = False
                if d.get('hsn_code') and not category.hsn_code:
                    category.hsn_code = d.get('hsn_code')
                    updated = True
                if sales_ledger and not category.sales_ledger:
                    category.sales_ledger = sales_ledger
                    updated = True
                if purchase_ledger and not category.purchase_ledger:
                    category.purchase_ledger = purchase_ledger
                    updated = True
                if updated:
                    category.save()

            # Auto-update complexity
            cat_count = ProductCategory.objects.filter(company=company).count()
            if cat_count >= 10 and company.settings.complexity_level < 3:
                company.settings.complexity_level = 3
                company.settings.enable_ledger_mapping = True
                company.settings.save()
            elif cat_count >= 6 and company.settings.complexity_level < 2:
                company.settings.complexity_level = 2
                company.settings.save()

            return Response({"success": True, "data": {"id": str(category.id), "name": category.name}})
        except Exception as e:
            return Response({"success": False, "error": str(e)}, status=400)

class ProductCategoryDetailView(APIView):
    def get_permissions(self):
        if self.request.method in ['GET', 'HEAD', 'OPTIONS']:
            return [IsAuthenticated(), IsCompanyMember()]
        return [IsAuthenticated(), CanManageInventory()]

    def patch(self, request, company_id, category_id):
        try:
            company = Company.objects.get(id=company_id, users__user=request.user)
            category = ProductCategory.objects.get(id=category_id, company=company)
            data = request.data

            if 'name' in data: category.name = data['name']
            if 'hsn_code' in data: category.hsn_code = data['hsn_code']
            if 'gst_rate' in data: category.gst_rate = data['gst_rate']

            category.save()
            return Response({"success": True, "data": {"id": str(category.id), "name": category.name}})
        except Exception as e:
            return Response({"success": False, "error": str(e)}, status=400)

    def delete(self, request, company_id, category_id):
        try:
            company = Company.objects.get(id=company_id, users__user=request.user)
            category = ProductCategory.objects.get(id=category_id, company=company)
            category.delete()
            return Response({"success": True})
        except Exception as e:
            return Response({"success": False, "error": str(e)}, status=400)

def is_integer_unit(unit_str):
    if not unit_str:
        return True # Default unit is PCS
    u = str(unit_str).strip().upper()
    fractional_units = ['KG', 'KGS', 'KILOGRAM', 'KILOGRAMS', 'LTR', 'LTRS', 'LITRE', 'LITRES', 'LITER', 'LITERS', 'MTR', 'MTRS', 'METER', 'METERS', 'METRE', 'METRES']
    return u not in fractional_units

class ProductListView(APIView):
    def get_permissions(self):
        if self.request.method in ['GET', 'HEAD', 'OPTIONS']:
            return [IsAuthenticated(), IsCompanyMember()]
        return [IsAuthenticated(), CanManageInventory()]
    
    def get(self, request, company_id):
        try:
            company = Company.objects.get(id=company_id, users__user=request.user)
            category_id = request.query_params.get('category')
            search_query = request.query_params.get('q') or request.query_params.get('search')
            brand_filter = request.query_params.get('brand')
            
            from django.db.models import Exists, OuterRef, Q
            from apps.accounting.models import VoucherItem

            has_posted_purchase_subquery = VoucherItem.objects.filter(
                product=OuterRef('pk'),
                voucher__voucher_type='PURCHASE',
                voucher__status='POSTED'
            )

            qs = Product.objects.filter(company=company).select_related('category').annotate(
                has_posted_purchase=Exists(has_posted_purchase_subquery)
            ).order_by('-created_at')

            if category_id:
                if category_id == 'unassigned':
                    qs = qs.filter(category__isnull=True)
                else:
                    qs = qs.filter(category_id=category_id)

            if brand_filter:
                qs = qs.filter(brand__iexact=brand_filter.strip())

            if search_query:
                terms = [t.strip() for t in search_query.strip().split() if t.strip()]
                for term in terms:
                    qs = qs.filter(
                        Q(name__icontains=term) |
                        Q(brand__icontains=term) |
                        Q(alias__icontains=term) |
                        Q(sku__icontains=term) |
                        Q(barcode__icontains=term) |
                        Q(description__icontains=term) |
                        Q(attributes__icontains=term)
                    )
                
            category_stock_val = Decimal('0.00')
            category_retail_val = Decimal('0.00')
            category_stock_qty = Decimal('0.00')

            data = []
            for p in qs:
                sq = p.stock_quantity if p.stock_quantity is not None else Decimal('0.00')
                pp = p.purchase_price if p.purchase_price is not None else Decimal('0.00')
                sp = p.selling_price if p.selling_price is not None else Decimal('0.00')
                if sq > Decimal('0.00'):
                    category_stock_val += (sq * pp)
                    category_retail_val += (sq * sp)
                    category_stock_qty += sq

                has_posted_purchase = bool(getattr(p, 'has_posted_purchase', False))
                data.append({
                    "id": str(p.id),
                    "name": p.name,
                    "alias": p.alias or "",
                    "brand": p.brand or "",
                    "description": p.description or "",
                    "attributes": p.attributes or {},
                    "sku": p.sku,
                    "barcode": p.barcode or "",
                    "category": p.category.name if p.category else "Unassigned",
                    "category_id": str(p.category.id) if p.category else None,
                    "hsn_code": p.hsn_code if p.tax_override else (p.category.hsn_code if p.category and p.category.hsn_code else (p.hsn_code or "")),
                    "unit": p.unit,
                    "alternate_unit": p.alternate_unit or "",
                    "conversion_factor": str(p.conversion_factor),
                    "gst_rate": str(p.gst_rate) if p.tax_override else (str(p.category.gst_rate) if p.category else str(p.gst_rate)),
                    "tax_override": p.tax_override,
                    "selling_price": p.selling_price,
                    "wholesaler_price": p.wholesaler_price,
                    "min_selling_price": p.min_selling_price,
                    "purchase_price": p.purchase_price,
                    "purchase_price_from_invoice": getattr(p, 'purchase_price_from_invoice', False) and has_posted_purchase,
                    "stock_quantity": int(round(sq)) if is_integer_unit(p.unit) else sq,
                    "has_invoice_stock": has_posted_purchase,
                    "costing_method": getattr(p, 'costing_method', 'AVG_COST') or 'AVG_COST',
                    "reorder_level": p.reorder_level,
                    "track_batches": p.track_batches,
                    "track_serial_numbers": p.track_serial_numbers
                })
            
            return Response({
                "success": True, 
                "data": data,
                "summary": {
                    "total_stock_value": str(category_stock_val.quantize(Decimal('0.01'))),
                    "total_retail_value": str(category_retail_val.quantize(Decimal('0.01'))),
                    "total_stock_quantity": str(category_stock_qty),
                    "total_items": len(data),
                }
            })
        except Exception as e:
            return Response({"success": False, "error": str(e)}, status=400)

    def post(self, request, company_id):
        try:
            company = Company.objects.get(id=company_id, users__user=request.user)
            data = request.data
            
            import uuid
            sku = data.get('sku') or data.get('name', 'UNKNOWN').upper()[:3] + '-' + str(uuid.uuid4())[:6]

            category = None
            if data.get('category_id'):
                category = ProductCategory.objects.get(id=data['category_id'], company=company)
            elif data.get('category_name'):
                category, _ = ProductCategory.objects.get_or_create(
                    company=company, 
                    name=data.get('category_name')
                )

            # Feature 3: Tax Overrides logic
            tax_override = data.get('tax_override', False)
            if tax_override:
                active_hsn = data.get('override_hsn_code', '')
                active_gst = to_decimal(data.get('override_gst_rate', '0.00'))
            else:
                active_hsn = category.hsn_code if category else data.get('hsn_code', '')
                active_gst = to_decimal(category.gst_rate if category else data.get('gst_rate', '18.00'))

            purchase_price = to_decimal(data.get('purchase_price', '0.00'))
            selling_price = to_decimal(data.get('selling_price', '0.00'))
            wholesaler_price = to_decimal(data.get('wholesaler_price', '0.00'))
            min_selling_price = to_decimal(data.get('min_selling_price', '0.00'))
            reorder_level = to_decimal(data.get('reorder_level', '0.00'))
            conversion_factor = to_decimal(data.get('conversion_factor', '1.0000'))
            override_gst_rate = to_decimal(data['override_gst_rate']) if data.get('override_gst_rate') else None

            attributes = data.get('attributes') or {}
            if not isinstance(attributes, dict):
                try:
                    import json
                    attributes = json.loads(attributes)
                except Exception:
                    attributes = {}

            with transaction.atomic():
                product = Product.objects.create(
                    company=company,
                    category=category,
                    name=data.get('name'),
                    brand=data.get('brand', ''),
                    alias=data.get('alias', ''),
                    sku=sku,
                    barcode=data.get('barcode', ''),
                    description=data.get('description', ''),
                    attributes=attributes,
                    unit=data.get('unit', 'PCS'),
                    alternate_unit=data.get('alternate_unit', ''),
                    conversion_factor=conversion_factor,
                    hsn_code=active_hsn,
                    gst_rate=active_gst,
                    tax_override=tax_override,
                    override_hsn_code=data.get('override_hsn_code', ''),
                    override_gst_rate=override_gst_rate,
                    selling_price=selling_price,
                    wholesaler_price=wholesaler_price,
                    min_selling_price=min_selling_price,
                    purchase_price=purchase_price,
                    reorder_level=reorder_level,
                    costing_method=data.get('costing_method', 'AVG_COST'),
                    track_batches=data.get('track_batches', False),
                    track_serial_numbers=data.get('track_serial_numbers', False)
                )

                # Handle Opening Stock (Feature 7)
                opening_qty = to_decimal(data.get('opening_qty', '0.00'))
                if is_integer_unit(product.unit):
                    opening_qty = Decimal(int(round(opening_qty)))
                if opening_qty > Decimal('0.00'):
                    from apps.inventory.models import Warehouse, InventoryEntry
                    # Find default warehouse or use provided
                    warehouse_id = data.get('warehouse_id')
                    if warehouse_id:
                        warehouse = Warehouse.objects.get(id=warehouse_id, company=company)
                    else:
                        warehouse = Warehouse.objects.filter(company=company).first()
                        if not warehouse:
                            warehouse = Warehouse.objects.create(company=company, name="Main Warehouse")
                    
                    InventoryEntry.objects.create(
                        company=company,
                        product=product,
                        warehouse=warehouse,
                        movement_type='IN',
                        quantity=opening_qty,
                        rate=purchase_price,
                        total_value=(opening_qty * purchase_price).quantize(Decimal('0.01')),
                        batch_number=data.get('opening_batch_number', ''),
                        expiry_date=data.get('opening_expiry_date', None) or None,
                        serial_number=data.get('opening_serial_number', '')
                    )
                    
                    # Update product stock
                    product.stock_quantity = opening_qty
                    product.save(update_fields=['stock_quantity'])

            return Response({
                "success": True, 
                "data": {
                    "id": str(product.id), 
                    "name": product.name,
                    "sku": product.sku
                }
            }, status=201)
        except Exception as e:
            return Response({"success": False, "error": str(e)}, status=400)



class ProductDetailView(APIView):
    def get_permissions(self):
        if self.request.method in ['GET', 'HEAD', 'OPTIONS']:
            return [IsAuthenticated(), IsCompanyMember()]
        return [IsAuthenticated(), CanManageInventory()]

    def get(self, request, company_id, product_id):
        try:
            company = Company.objects.get(id=company_id, users__user=request.user)
            p = Product.objects.select_related('category').get(id=product_id, company=company)
            sq = p.stock_quantity if p.stock_quantity is not None else Decimal('0.00')
            return Response({
                "success": True,
                "data": {
                    "id": str(p.id),
                    "name": p.name,
                    "alias": p.alias or "",
                    "brand": p.brand or "",
                    "description": p.description or "",
                    "attributes": p.attributes or {},
                    "sku": p.sku,
                    "barcode": p.barcode or "",
                    "category": p.category.name if p.category else "Unassigned",
                    "category_id": str(p.category.id) if p.category else None,
                    "hsn_code": p.hsn_code or "",
                    "unit": p.unit,
                    "alternate_unit": p.alternate_unit or "",
                    "conversion_factor": str(p.conversion_factor),
                    "gst_rate": str(p.gst_rate),
                    "tax_override": p.tax_override,
                    "selling_price": p.selling_price,
                    "wholesaler_price": p.wholesaler_price,
                    "min_selling_price": p.min_selling_price,
                    "purchase_price": p.purchase_price,
                    "stock_quantity": int(round(sq)) if is_integer_unit(p.unit) else sq,
                    "costing_method": getattr(p, 'costing_method', 'AVG_COST') or 'AVG_COST',
                    "reorder_level": p.reorder_level,
                    "track_batches": p.track_batches,
                    "track_serial_numbers": p.track_serial_numbers
                }
            })
        except Exception as e:
            return Response({"success": False, "error": str(e)}, status=400)

    def patch(self, request, company_id, product_id):
        try:
            company = Company.objects.get(id=company_id, users__user=request.user)
            product = Product.objects.get(id=product_id, company=company)
            data = request.data

            if 'name' in data: product.name = data['name']
            if 'alias' in data: product.alias = data['alias']
            if 'brand' in data: product.brand = data['brand']
            if 'category_id' in data:
                from apps.inventory.models import ProductCategory
                new_cat_id = data['category_id']
                if new_cat_id in (None, ''):
                    product.category = None
                else:
                    try:
                        new_cat = ProductCategory.objects.get(id=new_cat_id, company=company)
                    except ProductCategory.DoesNotExist:
                        return Response({"success": False, "error": "Selected category not found for this company."}, status=400)
                    product.category = new_cat
                    if new_cat.hsn_code and not product.hsn_code:
                        product.hsn_code = new_cat.hsn_code
            if 'description' in data: product.description = data['description']
            if 'barcode' in data: product.barcode = data['barcode']
            if 'attributes' in data:
                attrs = data['attributes']
                if isinstance(attrs, dict):
                    product.attributes = attrs
                elif isinstance(attrs, str):
                    try:
                        import json
                        product.attributes = json.loads(attrs)
                    except Exception:
                        pass
            if 'selling_price' in data: product.selling_price = to_decimal(data['selling_price'])
            if 'wholesaler_price' in data: product.wholesaler_price = to_decimal(data['wholesaler_price'])
            if 'min_selling_price' in data: product.min_selling_price = to_decimal(data['min_selling_price'])
            if 'purchase_price' in data: 
                product.purchase_price = to_decimal(data['purchase_price'])
                product.purchase_price_from_invoice = False
            if 'sku' in data: product.sku = data['sku']
            if 'unit' in data: product.unit = data['unit']
            if 'costing_method' in data: product.costing_method = data['costing_method']
            if 'reorder_level' in data: product.reorder_level = to_decimal(data['reorder_level'])
            
            if 'stock_quantity' in data:
                new_stock = to_decimal(data['stock_quantity'])
                if is_integer_unit(product.unit):
                    new_stock = Decimal(int(round(new_stock)))
                product.stock_quantity = new_stock
                
                # Also update the Opening Stock InventoryEntry
                from apps.inventory.models import InventoryEntry, Warehouse
                curr_pp = to_decimal(product.purchase_price)
                opening_entry = InventoryEntry.objects.filter(product=product, voucher_id__isnull=True).first()
                if opening_entry:
                    if new_stock == Decimal('0.00'):
                        opening_entry.delete()
                    else:
                        opening_entry.quantity = new_stock
                        opening_entry.rate = curr_pp
                        opening_entry.total_value = (new_stock * curr_pp).quantize(Decimal('0.01'))
                        opening_entry.save()
                elif new_stock > Decimal('0.00'):
                    warehouse = Warehouse.objects.filter(company=company).first()
                    if not warehouse:
                        warehouse = Warehouse.objects.create(company=company, name="Main Warehouse")
                    InventoryEntry.objects.create(
                        company=company,
                        product=product,
                        warehouse=warehouse,
                        movement_type='IN',
                        quantity=new_stock,
                        rate=curr_pp,
                        total_value=(new_stock * curr_pp).quantize(Decimal('0.01'))
                    )

            product.save()
            return Response({"success": True, "data": {"id": str(product.id), "name": product.name}})
        except Exception as e:
            return Response({"success": False, "error": str(e)}, status=400)

    def delete(self, request, company_id, product_id):
        try:
            company = Company.objects.get(id=company_id, users__user=request.user)
            product = Product.objects.get(id=product_id, company=company)
            
            # Check if product is used in vouchers
            from apps.accounting.models import VoucherItem
            if VoucherItem.objects.filter(product=product).exists():
                return Response({
                    "success": False, 
                    "error": f"Cannot delete {product.name} because it is used in one or more vouchers. Please delete the vouchers first or just rename this item."
                }, status=400)
                
            # Check if product has inventory entries (opening stock, etc.)
            from apps.inventory.models import InventoryEntry
            if InventoryEntry.objects.filter(product=product).exists():
                return Response({
                    "success": False, 
                    "error": f"Cannot delete {product.name} because it has active stock entries. Please clear its stock first or just rename this item."
                }, status=400)
                
            product.delete()
            return Response({"success": True, "message": "Product deleted successfully"})
        except Exception as e:
            # Generic fallback for ProtectedError
            if 'ProtectedError' in type(e).__name__ or 'protected foreign keys' in str(e):
                return Response({
                    "success": False, 
                    "error": f"Cannot delete {product.name} because it is being used by other records in the system."
                }, status=400)
            return Response({"success": False, "error": str(e)}, status=400)


class WarehouseListView(APIView):
    def get_permissions(self):
        if self.request.method in ['GET', 'HEAD', 'OPTIONS']:
            return [IsAuthenticated(), IsCompanyMember()]
        return [IsAuthenticated(), CanManageInventory()]
    
    def get(self, request, company_id):
        try:
            company = Company.objects.get(id=company_id, users__user=request.user)
            from .models import Warehouse
            warehouses = Warehouse.objects.filter(company=company)
            data = [
                {
                    "id": str(w.id),
                    "name": w.name,
                } for w in warehouses
            ]
            return Response({"success": True, "data": data})
        except Exception as e:
            return Response({"success": False, "error": str(e)}, status=400)


class BulkBrandDiscountUpdateAPIView(APIView):
    permission_classes = [IsAuthenticated, CanManageInventory]

    def post(self, request, company_id):
        try:
            company = Company.objects.get(id=company_id, users__user=request.user)
            category_id = request.data.get('category_id')
            brand = request.data.get('brand')
            discount_percent = request.data.get('discount_percent')
            
            if not category_id or not brand or discount_percent is None:
                return Response({"success": False, "error": "category_id, brand, and discount_percent are required"}, status=400)
                
            discount_factor = (Decimal('100.00') - to_decimal(discount_percent)) / Decimal('100.00')
            
            # Get products
            products = Product.objects.filter(company=company, category_id=category_id, brand=brand)
            updated_count = 0
            for p in products:
                new_purchase_price = (to_decimal(p.selling_price) * discount_factor).quantize(Decimal('0.01'))
                p.purchase_price = new_purchase_price
                p.purchase_price_from_invoice = False
                p.save(update_fields=['purchase_price', 'purchase_price_from_invoice'])
                updated_count += 1
                
            return Response({
                "success": True, 
                "message": f"Updated purchase price for {updated_count} items."
            })
        except Exception as e:
            return Response({"success": False, "error": str(e)}, status=400)

class PriceListBulkImportAPIView(APIView):
    permission_classes = [IsAuthenticated, CanManageInventory]

    def post(self, request, company_id):
        try:
            from apps.companies.models import Company
            from .services.price_list_service import PriceListService
            company = Company.objects.get(id=company_id, users__user=request.user)
            category_id = request.data.get('category_id')
            brand = request.data.get('brand', '')
            items = request.data.get('items', [])

            if not category_id:
                return Response({"success": False, "error": "Category is required."}, status=400)
            if not items:
                return Response({"success": False, "error": "No items provided for import."}, status=400)

            result = PriceListService.bulk_import_price_list(
                company=company,
                category_id=category_id,
                brand=brand,
                items_data=items,
                user=request.user
            )
            return Response(result)
        except Exception as e:
            return Response({"success": False, "error": str(e)}, status=400)


class ParsePriceListPdfAPIView(APIView):
    permission_classes = [IsAuthenticated, CanManageInventory]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request, company_id):
        try:
            import base64
            from apps.companies.models import Company
            from .services.price_list_service import PriceListService
            company = Company.objects.filter(id=company_id).first()
            if not company:
                return Response({"success": False, "error": "Company not found."}, status=404)

            has_access = company.users.filter(user=request.user).exists()
            if not has_access:
                return Response({"success": False, "error": "Unauthorized access to this company."}, status=403)

            filename = request.data.get('filename', '')
            brand = request.data.get('brand', '')
            scan_mode = request.data.get('scan_mode', 'auto')

            file_obj = request.FILES.get('file')
            file_base64 = request.data.get('file_base64')

            if not file_obj and not file_base64:
                return Response({"success": False, "error": "PDF file or file_base64 is required."}, status=400)

            if file_obj:
                raw_bytes = file_obj.read()
                filename = filename or getattr(file_obj, 'name', '')
            else:
                b64 = file_base64
                if "," in b64:
                    b64 = b64.split(",", 1)[1]
                missing_padding = len(b64) % 4
                if missing_padding:
                    b64 += '=' * (4 - missing_padding)
                raw_bytes = base64.b64decode(b64)

            result = PriceListService.parse_pdf_price_list(
                raw_bytes, 
                filename=filename, 
                user_brand=brand,
                scan_mode=scan_mode
            )
            return Response(result)
        except Exception as e:
            return Response({"success": False, "error": str(e)}, status=400)


class CombineInventoryItemsAPIView(APIView):
    permission_classes = [IsAuthenticated, CanManageInventory]

    def post(self, request, company_id):
        try:
            company = Company.objects.get(id=company_id, users__user=request.user)
            from apps.inventory.services.normalization_service import combine_and_deduplicate_inventory
            dry_run = request.data.get('dry_run', False)
            report = combine_and_deduplicate_inventory(company_id=company.id, dry_run=dry_run)
            return Response(report, status=200)
        except Company.DoesNotExist:
            return Response({"success": False, "error": "Company not found or unauthorized."}, status=404)
        except Exception as e:
            return Response({"success": False, "error": str(e)}, status=500)


class ProductHistoryAPIView(APIView):
    permission_classes = [IsAuthenticated, IsCompanyMember]

    def get(self, request, company_id, product_id):
        try:
            company = Company.objects.get(id=company_id, users__user=request.user)
            from apps.inventory.services.item_analytics_service import ItemAnalyticsService
            result = ItemAnalyticsService.get_product_invoice_history(product_id=product_id, company=company)
            if not result:
                return Response({"success": False, "error": "Product not found."}, status=404)
            return Response({"success": True, "data": result})
        except Exception as e:
            return Response({"success": False, "error": str(e)}, status=400)


class InventoryItemAnalyticsAPIView(APIView):
    permission_classes = [IsAuthenticated, IsCompanyMember]

    def get(self, request, company_id):
        try:
            company = Company.objects.get(id=company_id, users__user=request.user)
            category_id = request.query_params.get('category_id')
            if category_id in ['ALL', 'all', '', None]:
                category_id = None
            limit = int(request.query_params.get('limit', 10))
            reorder_limit = int(request.query_params.get('reorder_limit', 150))
            default_min_stock = float(request.query_params.get('default_min_stock', 10.0))
            from apps.inventory.services.item_analytics_service import ItemAnalyticsService
            result = ItemAnalyticsService.get_top_moving_items(
                company=company,
                category_id=category_id,
                limit=limit,
                reorder_limit=reorder_limit,
                default_min_stock=default_min_stock
            )
            return Response({"success": True, "data": result})
        except Exception as e:
            return Response({"success": False, "error": str(e)}, status=400)


class BulkUpdateMinStockAPIView(APIView):
    """
    Mass-wise updates the minimum required stock quantity (reorder_level) for:
    - An explicit list of product IDs
    - All products in a specific category
    - Entire company catalog
    """
    permission_classes = [IsAuthenticated, IsCompanyMember]

    def post(self, request, company_id):
        try:
            company = Company.objects.get(id=company_id, users__user=request.user)
            min_stock = to_decimal(request.data.get('min_stock_level', 10.0))
            product_ids = request.data.get('product_ids', [])
            category_id = request.data.get('category_id')
            apply_all = request.data.get('apply_all', False)

            qs = Product.objects.filter(company=company, is_active=True)
            scope_desc = "entire catalog"

            if product_ids and len(product_ids) > 0:
                qs = qs.filter(id__in=product_ids)
                scope_desc = f"{len(product_ids)} selected items"
            elif category_id and category_id not in ['ALL', 'all', '', None]:
                cat = ProductCategory.objects.filter(id=category_id, company=company).first()
                cat_name = cat.name if cat else "category"
                qs = qs.filter(category_id=category_id)
                scope_desc = f"all items in '{cat_name}'"
            elif not apply_all:
                return Response({"success": False, "error": "No items, category, or catalog scope selected for mass update."}, status=400)

            updated_count = qs.update(reorder_level=min_stock)

            return Response({
                "success": True,
                "updated_count": updated_count,
                "min_stock_level": str(min_stock),
                "scope": scope_desc,
                "message": f"Successfully updated minimum required quantity to {min_stock} for {updated_count} items ({scope_desc})."
            })
        except Exception as e:
            return Response({"success": False, "error": str(e)}, status=400)


class PriceListJobCreateAPIView(APIView):
    permission_classes = [IsAuthenticated, CanManageInventory]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request, company_id):
        try:
            import base64
            from apps.companies.models import Company
            from .models import ProductCategory
            from .services.price_list_service import PriceListService

            company = Company.objects.filter(id=company_id).first()
            if not company:
                return Response({"success": False, "error": "Company not found."}, status=404)
            if not company.users.filter(user=request.user).exists():
                return Response({"success": False, "error": "Unauthorized access to company."}, status=403)

            category_id = request.data.get('category_id')
            category = ProductCategory.objects.filter(id=category_id, company=company).first() if category_id else None
            brand = request.data.get('brand', '')
            filename = request.data.get('filename', '')

            file_obj = request.FILES.get('file')
            file_base64 = request.data.get('file_base64')

            if not file_obj and not file_base64:
                return Response({"success": False, "error": "No document uploaded. Provide 'file' or 'file_base64'."}, status=400)

            if file_obj:
                raw_bytes = file_obj.read()
                filename = filename or getattr(file_obj, 'name', 'pricelist.pdf')
            else:
                b64 = file_base64
                if "," in b64:
                    b64 = b64.split(",", 1)[1]
                missing_padding = len(b64) % 4
                if missing_padding:
                    b64 += '=' * (4 - missing_padding)
                raw_bytes = base64.b64decode(b64)
                filename = filename or 'pricelist.pdf'

            job = PriceListService.create_import_job(
                company=company,
                category=category,
                brand=brand,
                file_bytes=raw_bytes,
                filename=filename,
                user=request.user
            )

            return Response({
                "success": True,
                "job_id": str(job.id),
                "status": job.status,
                "file_format": job.file_format,
                "total_detected": job.total_detected,
                "matched_count": job.matched_count,
                "new_count": job.new_count,
                "needs_review_count": job.needs_review_count,
                "brand": job.brand,
                "effective_date": job.effective_date
            }, status=201)
        except Exception as e:
            logger.exception(f"Price list job creation failed: {e}")
            return Response({"success": False, "error": str(e)}, status=400)


class PriceListJobDetailAPIView(APIView):
    permission_classes = [IsAuthenticated, CanManageInventory]

    def get(self, request, company_id, job_id):
        try:
            from apps.companies.models import Company
            from .models import PriceListImportJob

            company = Company.objects.filter(id=company_id).first()
            if not company:
                return Response({"success": False, "error": "Company not found."}, status=404)
            if not company.users.filter(user=request.user).exists():
                return Response({"success": False, "error": "Unauthorized access to company."}, status=403)

            job = PriceListImportJob.objects.filter(id=job_id, company=company).first()
            if not job:
                return Response({"success": False, "error": "Import job not found."}, status=404)

            items_qs = job.extracted_items.all().order_by('source_page', 'id')
            items_data = []
            for itm in items_qs:
                items_data.append({
                    "id": str(itm.id),
                    "source_page": itm.source_page,
                    "item_name": itm.item_name,
                    "normalized_name": itm.normalized_name,
                    "sku": itm.sku or "",
                    "barcode": itm.barcode or "",
                    "hsn_code": itm.hsn_code or "",
                    "unit": itm.unit,
                    "case_qty": itm.case_qty,
                    "section": itm.section or "",
                    "mrp": float(itm.mrp),
                    "selling_price": float(itm.selling_price),
                    "purchase_price": float(itm.purchase_price),
                    "matched_product_id": str(itm.matched_product_id) if itm.matched_product_id else None,
                    "matched_product_name": itm.matched_product.name if itm.matched_product else None,
                    "match_method": itm.match_method,
                    "match_confidence": itm.match_confidence,
                    "match_reason": itm.match_reason,
                    "existing_selling_price": float(itm.existing_selling_price) if itm.existing_selling_price is not None else None,
                    "existing_purchase_price": float(itm.existing_purchase_price) if itm.existing_purchase_price is not None else None,
                    "price_delta": float(itm.price_delta) if itm.price_delta is not None else None,
                    "price_delta_percent": float(itm.price_delta_percent) if itm.price_delta_percent is not None else None,
                    "confidence_tier": itm.confidence_tier,
                    "validation_warnings": itm.validation_warnings,
                    "proposed_action": itm.proposed_action,
                    "is_approved": itm.is_approved,
                    "is_applied": itm.is_applied,
                })

            return Response({
                "success": True,
                "job_id": str(job.id),
                "status": job.status,
                "source_filename": job.source_filename,
                "file_format": job.file_format,
                "brand": job.brand,
                "effective_date": job.effective_date,
                "total_detected": job.total_detected,
                "matched_count": job.matched_count,
                "new_count": job.new_count,
                "needs_review_count": job.needs_review_count,
                "applied_count": job.applied_count,
                "items": items_data
            })
        except Exception as e:
            return Response({"success": False, "error": str(e)}, status=400)


class PriceListJobCommitAPIView(APIView):
    permission_classes = [IsAuthenticated, CanManageInventory]

    def post(self, request, company_id, job_id):
        try:
            from apps.companies.models import Company
            from .models import PriceListImportJob
            from .services.price_list_service import PriceListService

            company = Company.objects.filter(id=company_id).first()
            if not company:
                return Response({"success": False, "error": "Company not found."}, status=404)
            if not company.users.filter(user=request.user).exists():
                return Response({"success": False, "error": "Unauthorized access to company."}, status=403)

            job = PriceListImportJob.objects.filter(id=job_id, company=company).first()
            if not job:
                return Response({"success": False, "error": "Import job not found."}, status=404)

            approved_ids = request.data.get('approved_item_ids')
            update_sp = request.data.get('update_selling_price', True)
            update_pp = request.data.get('update_purchase_price', False)

            result = PriceListService.commit_import_job(
                job=job,
                approved_item_ids=approved_ids,
                update_selling_price=update_sp,
                update_purchase_price=update_pp,
                user=request.user
            )

            return Response(result)
        except Exception as e:
            logger.exception(f"Price list job commit failed: {e}")
            return Response({"success": False, "error": str(e)}, status=400)


