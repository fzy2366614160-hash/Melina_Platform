"""打包后的前端不能靠本机旧会话跳过 Melina 核对。"""

from app.common.auth_gate import may_enter_without_melina


def test_local_frontend_must_verify_with_melina():
    assert may_enter_without_melina(
        "无法连接 backend（http://melina.com.cn/api/auth/me）：timed out",
        expired=False,
        data_plane="local",
    ) is False
    assert may_enter_without_melina(
        "HTTP 401 GET http://melina.com.cn/api/auth/me\n未认证或会话已过期",
        expired=True,
        data_plane="remote",
    ) is False
