from fastapi import FastAPI, HTTPException, Query
import httpx
import os
from datetime import datetime
from typing import Optional

# ============================================
# ตั้งค่า
# ============================================
# URL ของ API หลัก (เปลี่ยนเป็น URL จริงของคุณ)
BACKEND_URL = "https://repair-watershed-halo-classic.trycloudflare.com/combo"  # URL ของ API หลัก V2

# API Key สำหรับ Gateway (ต้องสร้างจาก Admin Panel ก่อน)
GATEWAY_API_KEY = "KEY-739021CACE1807C0"  # <-- เปลี่ยนเป็น API Key ที่สร้างจาก Admin Panel

TIMEOUT = 120  # timeout (วินาที)

# ============================================
# Logger แบบง่าย
# ============================================
os.makedirs("logs", exist_ok=True)

def log(message: str):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    log_msg = f"[{timestamp}] {message}"
    print(log_msg)
    
    try:
        with open(f"logs/gateway_{datetime.now().strftime('%Y%m%d')}.log", "a", encoding="utf-8") as f:
            f.write(log_msg + "\n")
    except:
        pass

# ============================================
# FastAPI
# ============================================
app = FastAPI(
    title="SSO Gateway API V2",
    description="Gateway สำหรับค้นหาข้อมูลจากระบบ สปส. ผ่าน SSO Search API V2",
    version="2.0"
)

@app.get("/health")
async def health():
    """เช็คสุขภาพของ Gateway และ Backend"""
    backend_status = "unknown"
    backend_details = {}
    
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            response = await client.get(f"{BACKEND_URL}/health")
            if response.status_code == 200:
                backend_status = "healthy"
                backend_details = response.json()
            else:
                backend_status = "unhealthy"
    except Exception as e:
        backend_status = "unreachable"
        backend_details = {"error": str(e)}
    
    return {
        "status": "running",
        "service": "SSO Gateway API V2",
        "backend_url": BACKEND_URL,
        "backend_status": backend_status,
        "backend_details": backend_details,
        "timestamp": datetime.now().isoformat()
    }

@app.get("/search")
async def search(
    id_card: str = Query(
        ..., 
        min_length=13, 
        max_length=13, 
        description="เลขบัตรประชาชน 13 หลัก"
    ),
    api_key: Optional[str] = Query(
        None,
        description="API Key (ถ้าไม่ระบุจะใช้ Gateway API Key)"
    )
):
    """
    🔍 ค้นหาข้อมูลจากระบบ สปส.
    
    - **id_card**: เลขบัตรประชาชน 13 หลัก (ตัวเลขเท่านั้น)
    - **api_key**: API Key สำหรับค้นหา (ไม่จำเป็น ถ้ากำหนด Gateway API Key ไว้แล้ว)
    
    **ตัวอย่าง:** `/search?id_card=1234567890123`
    """
    # ตรวจสอบว่าเป็นตัวเลข
    if not id_card.isdigit():
        raise HTTPException(status_code=400, detail="เลขบัตรต้องเป็นตัวเลขเท่านั้น")
    
    # ใช้ API Key จาก query string หรือจากค่าเริ่มต้น
    key_to_use = api_key if api_key else GATEWAY_API_KEY
    
    if not key_to_use:
        raise HTTPException(
            status_code=401,
            detail="ไม่ได้กำหนด API Key กรุณาติดต่อผู้ดูแลระบบ"
        )
    
    log(f"🔍 ค้นหา: {id_card} (Key: {key_to_use[:15]}...)")
    
    try:
        # ส่งต่อให้ API หลัก V2
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            response = await client.get(
                f"{BACKEND_URL}/combo",
                params={
                    "id_card": id_card,
                    "api_key": key_to_use
                }
            )
            
            # เช็ค status code
            if response.status_code == 200:
                data = response.json()
                
                if data.get("success"):
                    result_count = len(data.get('data', []))
                    log(f"✅ สำเร็จ: {id_card} → พบ {result_count} รายการ")
                else:
                    log(f"⚠️ ไม่พบข้อมูล: {id_card} - {data.get('message', 'ไม่พบข้อมูล')}")
                
                return data
            
            elif response.status_code == 401:
                log(f"🔒 API Key ไม่ถูกต้อง: {id_card}")
                raise HTTPException(
                    status_code=401,
                    detail="API Key ไม่ถูกต้องหรือหมดอายุ กรุณาตรวจสอบ API Key"
                )
            
            elif response.status_code == 403:
                error_msg = "API Key ถูกระงับการใช้งาน"
                try:
                    error_data = response.json()
                    error_msg = error_data.get("error", error_msg)
                except:
                    pass
                log(f"🚫 403 Forbidden: {id_card} - {error_msg}")
                raise HTTPException(status_code=403, detail=error_msg)
            
            elif response.status_code == 429:
                error_msg = "เกินขีดจำกัดการเรียกใช้งาน"
                try:
                    error_data = response.json()
                    error_msg = error_data.get("error", error_msg)
                except:
                    pass
                log(f"⏳ Rate Limit: {id_card} - {error_msg}")
                raise HTTPException(status_code=429, detail=error_msg)
            
            elif response.status_code == 503:
                log(f"⚠️ ระบบหลักไม่พร้อม: {id_card}")
                raise HTTPException(
                    status_code=503,
                    detail="ระบบหลักกำลังประมวลผลหรืออยู่ระหว่างการล็อกอิน กรุณาลองใหม่ในอีกสักครู่"
                )
            
            elif response.status_code == 400:
                try:
                    error_data = response.json()
                    detail = error_data.get("detail", "ข้อมูลไม่ถูกต้อง")
                except:
                    detail = "ข้อมูลไม่ถูกต้อง"
                raise HTTPException(status_code=400, detail=detail)
            
            else:
                # อ่านข้อความ error จาก response
                try:
                    error_data = response.json()
                    error_msg = error_data.get("error", error_data.get("detail", "เกิดข้อผิดพลาด"))
                except:
                    error_msg = f"เกิดข้อผิดพลาด (Status: {response.status_code})"
                
                log(f"❌ Error {response.status_code}: {id_card} - {error_msg}")
                raise HTTPException(status_code=response.status_code, detail=error_msg)
    
    except httpx.TimeoutException:
        log(f"⏰ Timeout: {id_card}")
        raise HTTPException(
            status_code=504,
            detail="ระบบหลักไม่ตอบสนองภายในเวลาที่กำหนด กรุณาลองใหม่"
        )
    
    except httpx.ConnectError:
        log(f"🔌 เชื่อมต่อไม่ได้: {BACKEND_URL}")
        raise HTTPException(
            status_code=502,
            detail=f"ไม่สามารถเชื่อมต่อระบบหลักได้ ({BACKEND_URL})"
        )
    
    except httpx.ReadError:
        log(f"📡 การเชื่อมต่อถูกตัด: {id_card}")
        raise HTTPException(
            status_code=502,
            detail="การเชื่อมต่อกับระบบหลักถูกตัดระหว่างทาง"
        )
    
    except Exception as e:
        if isinstance(e, HTTPException):
            raise e
        log(f"❌ Unexpected Error: {str(e)}")
        raise HTTPException(status_code=500, detail=f"เกิดข้อผิดพลาดภายใน Gateway: {str(e)}")

@app.get("/")
async def root():
    """หน้าแรก - ข้อมูลการใช้งาน"""
    return {
        "service": "SSO Gateway API V2",
        "version": "2.0",
        "description": "Gateway สำหรับค้นหาข้อมูลจากระบบ สปส.",
        "endpoint": "/search?id_card=เลข13หลัก",
        "example": "/search?id_card=1234567890123",
        "health_check": "/health",
        "note": "รองรับ API Key จาก SSO Search API V2",
        "backend": BACKEND_URL
    }

@app.get("/queue/stats")
async def queue_stats():
    """ดูสถิติคิวของ Backend"""
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.get(f"{BACKEND_URL}/queue/stats")
            return response.json()
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"ไม่สามารถดึงข้อมูลคิว: {str(e)}")

# ============================================
# Error Handlers
# ============================================

@app.exception_handler(404)
async def not_found_handler(request, exc):
    return {
        "success": False,
        "error": "ไม่พบเส้นทางที่ต้องการ",
        "available_endpoints": ["/search", "/health", "/", "/queue/stats"]
    }

# ============================================
# Startup
# ============================================
@app.on_event("startup")
async def startup():
    print("=" * 60)
    print("🚀 SSO Gateway API V2")
    print(f"📡 Backend: {BACKEND_URL}")
    print(f"🔑 Gateway Key: {GATEWAY_API_KEY[:15]}..." if GATEWAY_API_KEY else "⚠️ No API Key")
    print(f"🔍 Endpoint: /search?id_card=เลข13หลัก")
    print(f"💚 Health: /health")
    print("=" * 60)
    
    log(f"🚀 Gateway started - Backend: {BACKEND_URL}")
    
    # ทดสอบเชื่อมต่อ Backend
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            response = await client.get(f"{BACKEND_URL}/health")
            if response.status_code == 200:
                data = response.json()
                login_status = data.get("login_status", "unknown")
                print(f"✅ เชื่อมต่อ Backend สำเร็จ (Login: {login_status})")
                log(f"✅ Backend connected - Login: {login_status}")
            else:
                print(f"⚠️ Backend ตอบกลับ {response.status_code}")
                log(f"⚠️ Backend status: {response.status_code}")
    except Exception as e:
        print(f"⚠️ ไม่สามารถเชื่อมต่อ Backend: {e}")
        log(f"⚠️ Backend unreachable: {e}")

if __name__ == "__main__":
    import uvicorn
    
    # แสดงคำเตือนถ้าใช้ค่าเริ่มต้น
    if GATEWAY_API_KEY == "KEY-ADMIN-MASTER-2024":
        print("\n⚠️  คำเตือน: กำลังใช้ Admin Key เริ่มต้น")
        print("   แนะนำให้สร้าง API Key ใหม่จาก Admin Panel และเปลี่ยนค่า GATEWAY_API_KEY\n")
    
    if BACKEND_URL == "http://localhost:8000":
        print("ℹ️  ใช้ Backend URL เริ่มต้น: http://localhost:8000")
        print("   ถ้า Backend อยู่ที่อื่น ให้เปลี่ยนค่า BACKEND_URL\n")
    
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="info")