from fastapi import FastAPI, HTTPException, Query, status, Response
from pydantic import BaseModel, Field, EmailStr
from typing import List, Optional
from enum import Enum
import re

app = FastAPI(title="API Hệ thống Quản lý Tài sản Thiết bị CNTT (IT Asset Management)")


class AssetStatus(str, Enum):
    READY = "READY"
    ALLOCATED = "ALLOCATED"
    REPAIRING = "REPAIRING"
    SCRAPPED = "SCRAPPED"

class Asset(BaseModel):
    id: int
    serial_number: str
    model: str
    stock_available: int
    status: AssetStatus

class AssetCreate(BaseModel):
    serial_number: str = Field(..., description="Mã số Serial duy nhất")
    model: str = Field(..., min_length=2, max_length=255, description="Model thiết bị từ 2-255 ký tự")
    stock_available: int = Field(..., ge=0, description="Số lượng tồn kho phải >= 0")
    status: AssetStatus = Field(default=AssetStatus.READY)

class AssetUpdate(BaseModel):
    serial_number: Optional[str] = None
    model: Optional[str] = Field(None, min_length=2, max_length=255)
    stock_available: Optional[int] = Field(None, ge=0)
    status: Optional[AssetStatus] = None


class Allocation(BaseModel):
    id: int
    asset_id: int
    employee_email: str
    allocated_quantity: int
    start_date: str
    duration_months: int

class AllocationCreate(BaseModel):
    asset_id: int
    employee_email: str = Field(..., description="Email nhân viên nhận thiết bị")
    allocated_quantity: int = Field(..., gt=0, description="Số lượng cấp phát phải lớn hơn 0")
    start_date: str = Field(..., description="Định dạng YYYY-MM-DD")
    duration_months: int = Field(..., ge=1, le=12, description="Thời gian mượn từ 1 đến 12 tháng")

assets_db: List[Asset] = [
    Asset(id=1, serial_number="SN-MAC-01", model="MacBook Pro M3", stock_available=5, status=AssetStatus.READY),
    Asset(id=2, serial_number="SN-DELL-02", model="Dell UltraSharp 27", stock_available=10, status=AssetStatus.READY),
    Asset(id=3, serial_number="SN-THINK-03", model="ThinkPad X1 Carbon", stock_available=0, status=AssetStatus.REPAIRING)
]

allocations_db: List[Allocation] = [
    Allocation(id=1, asset_id=1, employee_email="dev.nguyen@company.com", allocated_quantity=1, start_date="2026-07-01", duration_months=12)
]

asset_id_counter = 4
allocation_id_counter = 2

EMAIL_REGEX = r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$"


@app.post("/assets", response_model=Asset, status_code=status.HTTP_201_CREATED)
def create_asset(asset_in: AssetCreate):
    global asset_id_counter

    for a in assets_db:
        if a.serial_number.upper() == asset_in.serial_number.upper():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Serial number '{asset_in.serial_number}' already exists."
            )

    new_asset = Asset(
        id=asset_id_counter,
        serial_number=asset_in.serial_number,
        model=asset_in.model,
        stock_available=asset_in.stock_available,
        status=asset_in.status
    )
    assets_db.append(new_asset)
    asset_id_counter += 1
    return new_asset

@app.get("/assets", response_model=List[Asset])
def get_assets(
    keyword: Optional[str] = Query(None, description="Tìm theo serial_number hoặc model"),
    status: Optional[AssetStatus] = Query(None, description="Lọc theo trạng thái thiết bị"),
    min_stock: Optional[int] = Query(None, description="Lọc số lượng tồn kho khả dụng tối thiểu", ge=0)
):
    results = assets_db

    # Lọc theo keyword (không phân biệt chữ hoa/thường)
    if keyword:
        kw = keyword.lower()
        results = [a for a in results if kw in a.serial_number.lower() or kw in a.model.lower()]

    # Lọc theo status chính xác
    if status:
        results = [a for a in results if a.status == status]

    # Lọc theo min_stock (stock_available >= min_stock)
    if min_stock is not None:
        results = [a for a in results if a.stock_available >= min_stock]

    return results

@app.get("/assets/{asset_id}", response_model=Asset)
def get_asset_detail(asset_id: int):
    for a in assets_db:
        if a.id == asset_id:
            return a
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asset not found")

@app.put("/assets/{asset_id}", response_model=Asset)
def update_asset(asset_id: int, asset_in: AssetUpdate):
    for a in assets_db:
        if a.id == asset_id:
            # Kiểm tra trùng serial nếu có cập nhật
            if asset_in.serial_number is not None:
                for other_a in assets_db:
                    if other_a.id != asset_id and other_a.serial_number.upper() == asset_in.serial_number.upper():
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail=f"Serial number '{asset_in.serial_number}' already exists."
                        )
                a.serial_number = asset_in.serial_number

            if asset_in.model is not None:
                a.model = asset_in.model
            if asset_in.stock_available is not None:
                a.stock_available = asset_in.stock_available
            if asset_in.status is not None:
                a.status = asset_in.status
            return a

    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asset not found")

@app.delete("/assets/{asset_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_asset(asset_id: int):
    for idx, a in enumerate(assets_db):
        if a.id == asset_id:
            assets_db.pop(idx)
            return Response(status_code=status.HTTP_204_NO_CONTENT)

    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asset not found")



@app.post("/allocations", response_model=Allocation, status_code=status.HTTP_201_CREATED)
def create_allocation(alloc_in: AllocationCreate):
    global allocation_id_counter

    if not re.match(EMAIL_REGEX, alloc_in.employee_email):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid employee email format."
        )

    target_asset = None
    for a in assets_db:
        if a.id == alloc_in.asset_id:
            target_asset = a
            break

    if not target_asset:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Asset ID does not exist."
        )

    if target_asset.status != AssetStatus.READY:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Selected asset is not READY for allocation."
        )

    if alloc_in.allocated_quantity > target_asset.stock_available:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Requested quantity ({alloc_in.allocated_quantity}) exceeds available stock ({target_asset.stock_available})."
        )


    target_asset.stock_available -= alloc_in.allocated_quantity

    if target_asset.stock_available == 0:
        target_asset.status = AssetStatus.ALLOCATED

    new_allocation = Allocation(
        id=allocation_id_counter,
        asset_id=alloc_in.asset_id,
        employee_email=alloc_in.employee_email,
        allocated_quantity=alloc_in.allocated_quantity,
        start_date=alloc_in.start_date,
        duration_months=alloc_in.duration_months
    )
    allocations_db.append(new_allocation)
    allocation_id_counter += 1
    return new_allocation

@app.get("/allocations", response_model=List[Allocation])
def get_allocations():
    return allocations_db
