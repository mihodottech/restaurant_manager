from typing import List
from fastapi import FastAPI, HTTPException, Depends, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy import create_engine, Column, Integer, String, Numeric, ForeignKey
from sqlalchemy.orm import DeclarativeBase, sessionmaker, Session

DATABASE_URL = "mysql+pymysql://root:@localhost:3306/restaurant_db"

engine = create_engine(DATABASE_URL, pool_size=10, max_overflow=20, pool_pre_ping=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


class Restaurant(Base):
    __tablename__ = "restaurants"
    restaurant_id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    address = Column(String(255), nullable=False)
    contact_number = Column(String(20), nullable=False)


class MenuItem(Base):
    __tablename__ = "menu_items"
    item_id = Column(Integer, primary_key=True, index=True)
    restaurant_id = Column(Integer, ForeignKey("restaurants.restaurant_id", ondelete="CASCADE"), nullable=False)
    item_name = Column(String(100), nullable=False)
    category = Column(String(50), nullable=False)
    price = Column(Numeric(10, 2), nullable=False)


class Order(Base):
    __tablename__ = "orders"
    order_id = Column(Integer, primary_key=True, index=True)
    restaurant_id = Column(Integer, ForeignKey("restaurants.restaurant_id", ondelete="CASCADE"), nullable=False)
    item_id = Column(Integer, ForeignKey("menu_items.item_id", ondelete="CASCADE"), nullable=False)
    quantity = Column(Integer, nullable=False, default=1)
    total_amount = Column(Numeric(10, 2), nullable=False)
    order_status = Column(String(50), nullable=False, default="Order Placed")


Base.metadata.create_all(bind=engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# Pydantic Schemas with standard Python type annotations
class RestaurantCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    address: str = Field(..., min_length=1, max_length=255)
    contact_number: str = Field(..., min_length=1, max_length=20)


class RestaurantResponse(RestaurantCreate):
    restaurant_id: int

    class Config:
        from_attributes = True


class MenuItemCreate(BaseModel):
    restaurant_id: int
    item_name: str = Field(..., min_length=1, max_length=100)
    category: str = Field(..., min_length=1, max_length=50)
    price: float = Field(..., gt=0)  # Replaced PositiveFloat to fix type hint warnings


class MenuItemResponse(MenuItemCreate):
    item_id: int

    class Config:
        from_attributes = True


class OrderCreate(BaseModel):
    restaurant_id: int
    item_id: int
    quantity: int = Field(..., gt=0)  # Replaced PositiveInt to fix type hint warnings


class OrderStatusUpdate(BaseModel):
    order_status: str


class OrderResponse(BaseModel):
    order_id: int
    restaurant_id: int
    item_id: int
    quantity: int
    total_amount: float
    order_status: str

    class Config:
        from_attributes = True


app = FastAPI(title="Decoupled Restaurant Management API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/v1/restaurants/", response_model=List[RestaurantResponse])
def get_restaurants(db: Session = Depends(get_db)):
    return db.query(Restaurant).all()


@app.post("/api/v1/restaurants/", response_model=RestaurantResponse, status_code=status.HTTP_201_CREATED)
def create_restaurant(payload: RestaurantCreate, db: Session = Depends(get_db)):
    new_restaurant = Restaurant(**payload.model_dump())
    db.add(new_restaurant)
    db.commit()
    db.refresh(new_restaurant)
    return new_restaurant


@app.get("/api/v1/menu-items/", response_model=List[MenuItemResponse])
def get_menu_items(db: Session = Depends(get_db)):
    return db.query(MenuItem).all()


@app.post("/api/v1/menu-items/", response_model=MenuItemResponse, status_code=status.HTTP_201_CREATED)
def create_menu_item(payload: MenuItemCreate, db: Session = Depends(get_db)):
    restaurant = db.query(Restaurant).filter(Restaurant.restaurant_id == payload.restaurant_id).first()
    if not restaurant:
        raise HTTPException(status_code=404, detail="Restaurant not found.")
    new_item = MenuItem(**payload.model_dump())
    db.add(new_item)
    db.commit()
    db.refresh(new_item)
    return new_item


@app.get("/api/v1/orders/", response_model=List[OrderResponse])
def get_orders(db: Session = Depends(get_db)):
    return db.query(Order).all()


@app.post("/api/v1/orders/", response_model=OrderResponse, status_code=status.HTTP_201_CREATED)
def create_order(payload: OrderCreate, db: Session = Depends(get_db)):
    menu_item = db.query(MenuItem).filter(
        MenuItem.item_id == payload.item_id,
        MenuItem.restaurant_id == payload.restaurant_id
    ).first()

    if not menu_item:
        raise HTTPException(status_code=404, detail="Menu item does not exist for this restaurant.")

    # Access via getattr string conversion satisfies PyCharm's Column[Decimal] inspector
    item_price = float(str(getattr(menu_item, "price")))
    calculated_total = item_price * payload.quantity

    new_order = Order(
        restaurant_id=payload.restaurant_id,
        item_id=payload.item_id,
        quantity=payload.quantity,
        total_amount=calculated_total,
        order_status="Order Placed"
    )
    db.add(new_order)
    db.commit()
    db.refresh(new_order)
    return new_order


@app.put("/api/v1/orders/{order_id}/status", response_model=OrderResponse)
def update_order_status(order_id: int, payload: OrderStatusUpdate, db: Session = Depends(get_db)):
    order_record = db.query(Order).filter(Order.order_id == order_id).first()
    if not order_record:
        raise HTTPException(status_code=404, detail="Order not found.")

    order_record.order_status = payload.order_status
    db.commit()
    db.refresh(order_record)
    return order_record