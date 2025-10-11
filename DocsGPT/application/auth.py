"""
DocsGPT认证处理模块
功能：处理JWT令牌认证和用户身份验证
创建时间：2024年
依赖：python-jose用于JWT处理
"""
from jose import ExpiredSignatureError, JWTError, jwt  # JWT令牌处理库

from application.core.settings import settings  # 应用配置


def handle_auth(request, data={}):
    """
    处理请求认证的核心函数
    功能：验证JWT令牌并返回用户信息
    参数：
        request: Flask请求对象
        data: 额外数据（暂未使用）
    返回：
        dict: 解码后的令牌信息或错误信息
        None: 无令牌时返回
    """
    if settings.AUTH_TYPE in ["simple_jwt", "session_jwt", "user_login"]:  # 如果启用JWT认证
        jwt_token = request.headers.get("Authorization")  # 从请求头获取Authorization字段
        if not jwt_token:  # 如果没有令牌
            return None  # 返回None表示无认证

        jwt_token = jwt_token.replace("Bearer ", "")  # 移除Bearer前缀

        try:
            # 解码JWT令牌
            decoded_token = jwt.decode(
                jwt_token,  # JWT令牌
                settings.JWT_SECRET_KEY,  # 签名密钥
                algorithms=["HS256"],  # 使用HS256算法
                options={
                    "verify_exp": settings.AUTH_TYPE == "user_login"
                },  # user_login模式校验过期时间
            )
            return decoded_token  # 返回解码后的令牌信息
        except ExpiredSignatureError:
            return {
                "message": "Authentication error: token expired",  # 错误消息
                "error": "token_expired",  # 错误类型
            }
        except JWTError as e:  # 如果解码失败
            return {
                "message": f"Authentication error: {str(e)}",  # 错误消息
                "error": "invalid_token",  # 错误类型
            }
    else:  # 如果未启用认证
        return {"sub": "local"}  # 返回本地用户信息
