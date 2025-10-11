"""
routes.py - 用户认证与管理API路由
功能：提供登录、用户信息查询以及管理员用户管理接口
创建时间：2025年
依赖：Flask Web框架、MongoDB数据库、JWT
"""
import datetime

from flask import Blueprint, current_app, jsonify, make_response, request
from flask_restx import Namespace, Resource, fields
from jose import jwt

from application.api import api
from application.core.settings import settings
from application.security.roles import require_admin
from application.security.user_service import (
    UserAlreadyExistsError,
    UserNotFoundError,
    create_user,
    delete_user,
    ensure_default_admin,
    ensure_user_indexes,
    get_user_by_id,
    get_user_by_username,
    is_last_admin,
    list_users,
    serialize_user,
    update_user,
    verify_password,
)

ACCESS_TOKEN_EXPIRE_MINUTES = 60
JWT_ALGORITHM = "HS256"


auth_blueprint = Blueprint("auth", __name__)
auth_ns = Namespace("auth", description="Authentication and user management", path="/api/auth")
api.add_namespace(auth_ns)


login_model = auth_ns.model(
    "LoginRequest",
    {
        "username": fields.String(required=True, description="Username"),
        "password": fields.String(required=True, description="Password"),
    },
)

create_user_model = auth_ns.model(
    "CreateUserRequest",
    {
        "username": fields.String(required=True, description="New username"),
        "password": fields.String(required=True, description="Initial password"),
        "role": fields.String(
            required=False,
            description="User role (admin or user)",
            default="user",
            enum=["admin", "user"],
        ),
    },
)

update_user_model = auth_ns.model(
    "UpdateUserRequest",
    {
        "password": fields.String(required=False, description="New password"),
        "role": fields.String(
            required=False,
            description="User role (admin or user)",
            enum=["admin", "user"],
        ),
    },
)


def _ensure_auth_mode_enabled():
    if settings.AUTH_TYPE != "user_login":
        return make_response(
            jsonify({"success": False, "message": "AUTH_TYPE must be set to user_login"}),
            400,
        )
    if not settings.JWT_SECRET_KEY:
        return make_response(
            jsonify({"success": False, "message": "JWT_SECRET_KEY is not configured"}),
            500,
        )
    return None


def _create_access_token(user_doc):
    expire = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(
        minutes=ACCESS_TOKEN_EXPIRE_MINUTES
    )
    payload = {
        "sub": user_doc.get("user_id"),
        "username": user_doc.get("username"),
        "role": user_doc.get("role", "user"),
        "exp": expire,
    }
    token = jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)
    return token, expire


@auth_ns.route("/login")
class Login(Resource):
    @auth_ns.expect(login_model)
    def post(self):
        if (response := _ensure_auth_mode_enabled()) is not None:
            return response

        data = request.get_json() or {}
        username = data.get("username")
        password = data.get("password")

        if not username or not password:
            return make_response(jsonify({"success": False, "message": "Missing credentials"}), 400)

        ensure_user_indexes()
        ensure_default_admin()

        user_doc = get_user_by_username(username)
        if not user_doc or not verify_password(user_doc.get("password_hash", ""), password):
            current_app.logger.info("Invalid login attempt for user %s", username)
            return make_response(jsonify({"success": False, "message": "Invalid credentials"}), 401)

        token, expire = _create_access_token(user_doc)
        return make_response(
            jsonify(
                {
                    "token": token,
                    "expires_at": expire.isoformat(),
                    "user": serialize_user(user_doc),
                }
            ),
            200,
        )


@auth_ns.route("/logout")
class Logout(Resource):
    def post(self):
        if (response := _ensure_auth_mode_enabled()) is not None:
            return response
        return make_response(jsonify({"success": True}), 200)


@auth_ns.route("/me")
class Me(Resource):
    def get(self):
        if (response := _ensure_auth_mode_enabled()) is not None:
            return response

        decoded_token = getattr(request, "decoded_token", None)
        if not decoded_token:
            return make_response(jsonify({"success": False, "message": "Unauthorized"}), 401)

        user_id = decoded_token.get("sub")
        user_doc = get_user_by_id(user_id)
        if not user_doc:
            return make_response(jsonify({"success": False, "message": "User not found"}), 404)

        return make_response(jsonify({"success": True, "user": serialize_user(user_doc)}), 200)


@auth_ns.route("/users")
class Users(Resource):
    method_decorators = [require_admin]

    def get(self):
        if (response := _ensure_auth_mode_enabled()) is not None:
            return response
        users = list_users()
        return make_response(jsonify({"success": True, "users": users}), 200)

    @auth_ns.expect(create_user_model)
    def post(self):
        if (response := _ensure_auth_mode_enabled()) is not None:
            return response

        data = request.get_json() or {}
        username = data.get("username")
        password = data.get("password")
        role = data.get("role", "user")

        if not username or not password:
            return make_response(jsonify({"success": False, "message": "Missing required fields"}), 400)

        try:
            user_doc = create_user(username, password, role)
        except UserAlreadyExistsError:
            return make_response(jsonify({"success": False, "message": "Username already exists"}), 409)
        return make_response(jsonify({"success": True, "user": serialize_user(user_doc)}), 201)


@auth_ns.route("/users/<string:user_id>")
class UserDetail(Resource):
    method_decorators = [require_admin]

    @auth_ns.expect(update_user_model)
    def patch(self, user_id: str):
        if (response := _ensure_auth_mode_enabled()) is not None:
            return response

        data = request.get_json() or {}
        password = data.get("password")
        role = data.get("role")

        if role and role not in {"admin", "user"}:
            return make_response(jsonify({"success": False, "message": "Invalid role"}), 400)

        if role == "user" and is_last_admin(user_id):
            return make_response(jsonify({"success": False, "message": "Cannot demote the last admin"}), 400)

        try:
            updated = update_user(user_id, password=password, role=role)
        except UserNotFoundError:
            return make_response(jsonify({"success": False, "message": "User not found"}), 404)

        return make_response(jsonify({"success": True, "user": updated}), 200)

    def delete(self, user_id: str):
        if (response := _ensure_auth_mode_enabled()) is not None:
            return response

        if is_last_admin(user_id):
            return make_response(jsonify({"success": False, "message": "Cannot delete the last admin"}), 400)

        try:
            delete_user(user_id)
        except UserNotFoundError:
            return make_response(jsonify({"success": False, "message": "User not found"}), 404)

        return make_response(jsonify({"success": True}), 200)
