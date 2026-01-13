from fastapi import FastAPI
from pydantic import BaseModel, Field
from typing import List, Optional
import motor.motor_asyncio
import os
from dotenv import load_dotenv
from datetime import datetime
import certifi

load_dotenv()
app = FastAPI(title="Hệ thống sinh Test Case Mobile")

# Kết nối MongoDB Atlas với SSL certificate
client = motor.motor_asyncio.AsyncIOMotorClient(
    os.getenv("MONGODB_URI"),
    tlsCAFile=certifi.where()  # Sử dụng certificate từ certifi
)
db = client[os.getenv("MONGODB_DATABASE")]


# Định nghĩa cấu trúc Test Case (đã bỏ screen_name)
class TestCase(BaseModel):
    id: str
    title: str
    description: str
    preconditions: str
    steps: List[str]
    test_data: str
    expected_result: str
    priority: str
    platform: str  # iOS/Android
    request_id: Optional[str] = None  # Liên kết với RequestHistory
    model_name: Optional[str] = None  # GPT/Gemini/Claude
    created_at: datetime = Field(default_factory=datetime.now)


class FeatureRequest(BaseModel):
    user_id: str
    description: str


@app.post("/generate-testcase")
async def generate_testcase(request: FeatureRequest):
    """
    Sinh Test Case từ mô tả tính năng.
    Flow: Tạo RequestHistory -> Gọi AI Models -> Lưu AILogs -> Lưu TestCases
    """
    from bson import ObjectId
    from fastapi import HTTPException, status
    import time
    
    # 1. Kiểm tra user_id hợp lệ
    try:
        user = await db.users.find_one({"_id": ObjectId(request.user_id)})
    except:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User ID không hợp lệ"
        )
    
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy người dùng"
        )
    
    # 2. Tạo bản ghi RequestHistory (status: Processing)
    request_data = {
        "user_id": request.user_id,
        "input_description": request.description,
        "status": "Processing",
        "is_favorite": False,
        "timestamp": datetime.now()
    }
    request_result = await db.request_history.insert_one(request_data)
    request_id = str(request_result.inserted_id)
    
    try:
        # 3. Giả lập gọi các AI Models và ghi log
        ai_models = ["GPT", "Gemini", "Claude"]
        all_test_cases = []
        
        for model in ai_models:
            start_time = time.time()
            
            # Mock response từ AI (sau này thay bằng API thật)
            mock_response = {
                "model": model,
                "test_cases": [
                    {
                        "id": f"TC_{model.upper()}_01",
                        "title": f"[{model}] Kiểm tra đăng nhập thành công",
                        "description": f"Kiểm tra chức năng dựa trên yêu cầu: {request.description}",
                        "preconditions": "Ứng dụng đã cài đặt, có kết nối mạng.",
                        "steps": [
                            "1. Mở ứng dụng.",
                            "2. Nhập thông tin đăng nhập.",
                            "3. Nhấn nút Đăng nhập."
                        ],
                        "test_data": "User: test@example.com / Pass: 123456",
                        "expected_result": "Đăng nhập thành công, vào trang chủ.",
                        "priority": "High",
                        "platform": "Android/iOS",
                    }
                ]
            }
            
            execution_time = time.time() - start_time
            
            # Giả lập token usage
            token_usage = len(request.description) * 2 + 500
            
            # 4. Lưu AILog cho model này
            ai_log_data = {
                "request_id": request_id,
                "model_name": model,
                "response_raw_json": mock_response,
                "token_usage": token_usage,
                "execution_time": round(execution_time, 4),
                "timestamp": datetime.now()
            }
            await db.ai_logs.insert_one(ai_log_data)
            
            # Thu thập test cases từ model
            for tc in mock_response["test_cases"]:
                tc["request_id"] = request_id
                tc["model_name"] = model
                tc["created_at"] = datetime.now()
                all_test_cases.append(tc)
        
        # 5. Lưu tất cả TestCases vào MongoDB
        if all_test_cases:
            await db.testcases.insert_many(all_test_cases)
        
        # 6. Cập nhật RequestHistory status: Success
        await db.request_history.update_one(
            {"_id": ObjectId(request_id)},
            {"$set": {"status": "Success"}}
        )
        
        # 7. Convert ObjectId to string để có thể serialize JSON
        for tc in all_test_cases:
            if "_id" in tc:
                tc["_id"] = str(tc["_id"])
        
        return {
            "status": "success",
            "request_id": request_id,
            "models_used": ai_models,
            "total_test_cases": len(all_test_cases),
            "data": all_test_cases
        }
    
    except Exception as e:
        # Nếu có lỗi, cập nhật status: Failed
        await db.request_history.update_one(
            {"_id": ObjectId(request_id)},
            {"$set": {"status": "Failed"}}
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Lỗi khi sinh test case: {str(e)}"
        )


# Endpoint xem lịch sử yêu cầu
@app.get("/history")
async def get_history():
    """Lấy danh sách lịch sử yêu cầu (RequestHistory)"""
    cursor = db.request_history.find().sort("timestamp", -1)
    history = await cursor.to_list(length=100)
    
    return [
        {
            "id": str(item["_id"]),
            "user_id": item.get("user_id"),
            "input_description": item.get("input_description"),
            "status": item.get("status"),
            "is_favorite": item.get("is_favorite"),
            "timestamp": item.get("timestamp")
        }
        for item in history
    ]


@app.get("/testcases/request/{request_id}")
async def get_testcases_by_request(request_id: str):
    """Lấy danh sách test cases theo request_id"""
    cursor = db.testcases.find({"request_id": request_id}).sort("created_at", -1)
    testcases = await cursor.to_list(length=100)
    
    return [
        {
            "id": tc.get("id"),
            "_id": str(tc["_id"]),
            "title": tc.get("title"),
            "description": tc.get("description"),
            "preconditions": tc.get("preconditions"),
            "steps": tc.get("steps"),
            "test_data": tc.get("test_data"),
            "expected_result": tc.get("expected_result"),
            "priority": tc.get("priority"),
            "platform": tc.get("platform"),
            "request_id": tc.get("request_id"),
            "model_name": tc.get("model_name"),
            "created_at": tc.get("created_at")
        }
        for tc in testcases
    ]


@app.get("/testcases/{testcase_id}")
async def get_testcase_by_id(testcase_id: str):
    """Lấy thông tin test case theo ID"""
    try:
        testcase = await db.testcases.find_one({"_id": ObjectId(testcase_id)})
    except:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="TestCase ID không hợp lệ"
        )
    
    if not testcase:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy test case"
        )
    
    testcase["_id"] = str(testcase["_id"])
    return testcase
# ==================== USER MANAGEMENT ====================

from pydantic import EmailStr
import bcrypt
from fastapi import HTTPException, status


def hash_password(password: str) -> str:
    # Bcrypt chỉ hỗ trợ tối đa 72 bytes
    password_bytes = password.encode('utf-8')[:72]
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password_bytes, salt).decode('utf-8')


def verify_password(plain_password: str, hashed_password: str) -> bool:
    # Bcrypt chỉ hỗ trợ tối đa 72 bytes
    password_bytes = plain_password.encode('utf-8')[:72]
    return bcrypt.checkpw(password_bytes, hashed_password.encode('utf-8'))


# User Models
class UserCreate(BaseModel):
    username: str
    password: str
    email: EmailStr
    img_url: Optional[str] = None


class UserLogin(BaseModel):
    username: str
    password: str


class UserResponse(BaseModel):
    id: str
    username: str
    email: str
    img_url: Optional[str] = None
    created_at: datetime


class UserUpdate(BaseModel):
    email: Optional[EmailStr] = None
    img_url: Optional[str] = None


# User Endpoints
@app.post("/users/register", response_model=UserResponse)
async def register_user(user: UserCreate):
    """Đăng ký người dùng mới"""
    # Kiểm tra username đã tồn tại
    existing_user = await db.users.find_one({"username": user.username})
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Username đã tồn tại"
        )
    
    # Kiểm tra email đã tồn tại
    existing_email = await db.users.find_one({"email": user.email})
    if existing_email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email đã được sử dụng"
        )
    
    # Tạo user mới
    user_data = {
        "username": user.username,
        "password": hash_password(user.password),
        "email": user.email,
        "img_url": user.img_url,
        "created_at": datetime.now()
    }
    
    result = await db.users.insert_one(user_data)
    
    return UserResponse(
        id=str(result.inserted_id),
        username=user.username,
        email=user.email,
        img_url=user.img_url,
        created_at=user_data["created_at"]
    )


@app.post("/users/login")
async def login_user(user: UserLogin):
    """Đăng nhập người dùng"""
    db_user = await db.users.find_one({"username": user.username})
    
    if not db_user or not verify_password(user.password, db_user["password"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sai tên đăng nhập hoặc mật khẩu"
        )
    
    return {
        "status": "success",
        "message": "Đăng nhập thành công",
        "user": {
            "id": str(db_user["_id"]),
            "username": db_user["username"],
            "email": db_user["email"],
            "img_url": db_user.get("img_url")
        }
    }


@app.get("/users/{user_id}", response_model=UserResponse)
async def get_user(user_id: str):
    """Lấy thông tin người dùng theo ID"""
    from bson import ObjectId
    
    try:
        user = await db.users.find_one({"_id": ObjectId(user_id)})
    except:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="ID không hợp lệ"
        )
    
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy người dùng"
        )
    
    return UserResponse(
        id=str(user["_id"]),
        username=user["username"],
        email=user["email"],
        img_url=user.get("img_url"),
        created_at=user["created_at"]
    )


@app.put("/users/{user_id}", response_model=UserResponse)
async def update_user(user_id: str, user_update: UserUpdate):
    """Cập nhật thông tin người dùng"""
    from bson import ObjectId
    
    update_data = {k: v for k, v in user_update.dict().items() if v is not None}
    
    if not update_data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Không có dữ liệu để cập nhật"
        )
    
    try:
        result = await db.users.update_one(
            {"_id": ObjectId(user_id)},
            {"$set": update_data}
        )
    except:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="ID không hợp lệ"
        )
    
    if result.matched_count == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy người dùng"
        )
    
    user = await db.users.find_one({"_id": ObjectId(user_id)})
    return UserResponse(
        id=str(user["_id"]),
        username=user["username"],
        email=user["email"],
        img_url=user.get("img_url"),
        created_at=user["created_at"]
    )


@app.get("/users")
async def get_all_users():
    """Lấy danh sách tất cả người dùng"""
    cursor = db.users.find().sort("created_at", -1)
    users = await cursor.to_list(length=100)
    
    return [
        {
            "id": str(user["_id"]),
            "username": user["username"],
            "email": user["email"],
            "img_url": user.get("img_url"),
            "created_at": user["created_at"]
        }
        for user in users
    ]


# ==================== REQUEST HISTORY ====================

from bson import ObjectId
from typing import Literal
from enum import Enum


class RequestStatus(str, Enum):
    SUCCESS = "Success"
    FAILED = "Failed"
    PROCESSING = "Processing"


# RequestHistory Models
class RequestHistoryCreate(BaseModel):
    user_id: str
    input_description: str
    status: RequestStatus = RequestStatus.PROCESSING
    is_favorite: bool = False


class RequestHistoryResponse(BaseModel):
    id: str
    user_id: str
    input_description: str
    status: str
    is_favorite: bool
    timestamp: datetime


class RequestHistoryUpdate(BaseModel):
    status: Optional[RequestStatus] = None
    is_favorite: Optional[bool] = None


# RequestHistory Endpoints
@app.post("/requests", response_model=RequestHistoryResponse)
async def create_request(request: RequestHistoryCreate):
    """Tạo yêu cầu mới"""
    # Kiểm tra user_id hợp lệ
    try:
        user = await db.users.find_one({"_id": ObjectId(request.user_id)})
    except:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User ID không hợp lệ"
        )
    
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy người dùng"
        )
    
    request_data = {
        "user_id": request.user_id,
        "input_description": request.input_description,
        "status": request.status.value,
        "is_favorite": request.is_favorite,
        "timestamp": datetime.now()
    }
    
    result = await db.request_history.insert_one(request_data)
    
    return RequestHistoryResponse(
        id=str(result.inserted_id),
        user_id=request.user_id,
        input_description=request.input_description,
        status=request.status.value,
        is_favorite=request.is_favorite,
        timestamp=request_data["timestamp"]
    )


@app.get("/requests/{request_id}", response_model=RequestHistoryResponse)
async def get_request(request_id: str):
    """Lấy thông tin yêu cầu theo ID"""
    try:
        request = await db.request_history.find_one({"_id": ObjectId(request_id)})
    except:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Request ID không hợp lệ"
        )
    
    if not request:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy yêu cầu"
        )
    
    return RequestHistoryResponse(
        id=str(request["_id"]),
        user_id=request["user_id"],
        input_description=request["input_description"],
        status=request["status"],
        is_favorite=request["is_favorite"],
        timestamp=request["timestamp"]
    )


@app.get("/requests/user/{user_id}")
async def get_requests_by_user(user_id: str):
    """Lấy danh sách yêu cầu của người dùng"""
    cursor = db.request_history.find({"user_id": user_id}).sort("timestamp", -1)
    requests = await cursor.to_list(length=100)
    
    return [
        {
            "id": str(req["_id"]),
            "user_id": req["user_id"],
            "input_description": req["input_description"],
            "status": req["status"],
            "is_favorite": req["is_favorite"],
            "timestamp": req["timestamp"]
        }
        for req in requests
    ]


@app.put("/requests/{request_id}", response_model=RequestHistoryResponse)
async def update_request(request_id: str, request_update: RequestHistoryUpdate):
    """Cập nhật trạng thái yêu cầu"""
    update_data = {}
    if request_update.status is not None:
        update_data["status"] = request_update.status.value
    if request_update.is_favorite is not None:
        update_data["is_favorite"] = request_update.is_favorite
    
    if not update_data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Không có dữ liệu để cập nhật"
        )
    
    try:
        result = await db.request_history.update_one(
            {"_id": ObjectId(request_id)},
            {"$set": update_data}
        )
    except:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Request ID không hợp lệ"
        )
    
    if result.matched_count == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy yêu cầu"
        )
    
    request = await db.request_history.find_one({"_id": ObjectId(request_id)})
    return RequestHistoryResponse(
        id=str(request["_id"]),
        user_id=request["user_id"],
        input_description=request["input_description"],
        status=request["status"],
        is_favorite=request["is_favorite"],
        timestamp=request["timestamp"]
    )


@app.get("/requests/favorites/{user_id}")
async def get_favorite_requests(user_id: str):
    """Lấy danh sách yêu cầu yêu thích của người dùng"""
    cursor = db.request_history.find({
        "user_id": user_id,
        "is_favorite": True
    }).sort("timestamp", -1)
    requests = await cursor.to_list(length=100)
    
    return [
        {
            "id": str(req["_id"]),
            "user_id": req["user_id"],
            "input_description": req["input_description"],
            "status": req["status"],
            "is_favorite": req["is_favorite"],
            "timestamp": req["timestamp"]
        }
        for req in requests
    ]


# ==================== AI LOGS ====================

class ModelName(str, Enum):
    GPT = "GPT"
    GEMINI = "Gemini"
    CLAUDE = "Claude"


# AILogs Models
class AILogCreate(BaseModel):
    request_id: str
    model_name: ModelName
    response_raw_json: dict
    token_usage: int
    execution_time: float  # in seconds or ms


class AILogResponse(BaseModel):
    id: str
    request_id: str
    model_name: str
    response_raw_json: dict
    token_usage: int
    execution_time: float
    timestamp: datetime


# AILogs Endpoints
@app.post("/ai-logs", response_model=AILogResponse)
async def create_ai_log(log: AILogCreate):
    """Tạo log AI mới"""
    # Kiểm tra request_id hợp lệ
    try:
        request = await db.request_history.find_one({"_id": ObjectId(log.request_id)})
    except:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Request ID không hợp lệ"
        )
    
    if not request:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy yêu cầu"
        )
    
    log_data = {
        "request_id": log.request_id,
        "model_name": log.model_name.value,
        "response_raw_json": log.response_raw_json,
        "token_usage": log.token_usage,
        "execution_time": log.execution_time,
        "timestamp": datetime.now()
    }
    
    result = await db.ai_logs.insert_one(log_data)
    
    return AILogResponse(
        id=str(result.inserted_id),
        request_id=log.request_id,
        model_name=log.model_name.value,
        response_raw_json=log.response_raw_json,
        token_usage=log.token_usage,
        execution_time=log.execution_time,
        timestamp=log_data["timestamp"]
    )


@app.get("/ai-logs/{log_id}", response_model=AILogResponse)
async def get_ai_log(log_id: str):
    """Lấy thông tin log AI theo ID"""
    try:
        log = await db.ai_logs.find_one({"_id": ObjectId(log_id)})
    except:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Log ID không hợp lệ"
        )
    
    if not log:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy log"
        )
    
    return AILogResponse(
        id=str(log["_id"]),
        request_id=log["request_id"],
        model_name=log["model_name"],
        response_raw_json=log["response_raw_json"],
        token_usage=log["token_usage"],
        execution_time=log["execution_time"],
        timestamp=log["timestamp"]
    )


@app.get("/ai-logs/request/{request_id}")
async def get_ai_logs_by_request(request_id: str):
    """Lấy danh sách log AI của một yêu cầu"""
    cursor = db.ai_logs.find({"request_id": request_id}).sort("timestamp", -1)
    logs = await cursor.to_list(length=100)
    
    return [
        {
            "id": str(log["_id"]),
            "request_id": log["request_id"],
            "model_name": log["model_name"],
            "response_raw_json": log["response_raw_json"],
            "token_usage": log["token_usage"],
            "execution_time": log["execution_time"],
            "timestamp": log["timestamp"]
        }
        for log in logs
    ]


@app.get("/ai-logs/model/{model_name}")
async def get_ai_logs_by_model(model_name: ModelName):
    """Lấy danh sách log AI theo tên mô hình"""
    cursor = db.ai_logs.find({"model_name": model_name.value}).sort("timestamp", -1)
    logs = await cursor.to_list(length=100)
    
    return [
        {
            "id": str(log["_id"]),
            "request_id": log["request_id"],
            "model_name": log["model_name"],
            "response_raw_json": log["response_raw_json"],
            "token_usage": log["token_usage"],
            "execution_time": log["execution_time"],
            "timestamp": log["timestamp"]
        }
        for log in logs
    ]


@app.get("/ai-logs/stats/comparison")
async def get_ai_model_comparison():
    """So sánh hiệu năng các mô hình AI (cho Dashboard)"""
    models = ["GPT", "Gemini", "Claude"]
    stats = []
    
    for model in models:
        cursor = db.ai_logs.find({"model_name": model})
        logs = await cursor.to_list(length=1000)
        
        if logs:
            total_tokens = sum(log["token_usage"] for log in logs)
            total_time = sum(log["execution_time"] for log in logs)
            count = len(logs)
            
            stats.append({
                "model_name": model,
                "total_requests": count,
                "avg_token_usage": round(total_tokens / count, 2),
                "avg_execution_time": round(total_time / count, 2),
                "total_tokens": total_tokens,
                "total_execution_time": round(total_time, 2)
            })
        else:
            stats.append({
                "model_name": model,
                "total_requests": 0,
                "avg_token_usage": 0,
                "avg_execution_time": 0,
                "total_tokens": 0,
                "total_execution_time": 0
            })
    
    return {"comparison": stats}