from google import genai
import os

# 1. Cấu hình API Key
API_KEY = "YOUR_API_KEY"  # Thay bằng key của bạn
client = genai.Client(api_key=API_KEY)


def generate_test_cases(feature_description):
    # 2. Xây dựng Prompt (Dựa trên yêu cầu nhập mô tả tự nhiên) 
    prompt = f"""
    Bạn là một kỹ sư kiểm thử chuyên nghiệp. 
    Hãy sinh các test case cho chức năng: "{feature_description}".

    Yêu cầu kết quả trả về CHỈ bao gồm một mảng JSON với cấu trúc:
    [
      {{
        "id": "TC01",
        "title": "Tên test case",
        "steps": ["Bước 1", "Bước 2"],
        "expected_result": "Kết quả mong đợi",
        "priority": "High"
      }}
    ]
    """

    # 3. Gọi API theo chuẩn mới (sử dụng gemini-2.0-flash hoặc 1.5-flash)
    response = client.models.generate_content(
        model="gemini-2.0-flash",
        contents=prompt
    )

    return response.text


if __name__ == "__main__":
    # Nhập mô tả tính năng phần mềm [cite: 9]
    feature = "Chức năng đăng nhập bằng số điện thoại và mã OTP"
    print("--- Đang sinh Test Case tự động... ---")
    try:
        result = generate_test_cases(feature)
        print(result)
    except Exception as e:
        print(f"Có lỗi xảy ra: {e}")