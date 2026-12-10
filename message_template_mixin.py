"""저장된 메시지(주제 이름 + 내용) 관리.

사용자가 메시지 내용을 주제 이름으로 저장해두고, 나중에 탭을 눌러
즉시 그 내용을 다시 불러올 수 있게 한다. 데이터는 계정 설정과 함께
서버(MySQL)에 저장되어 다른 PC에서 로그인해도 그대로 보인다.
"""
from tkinter import messagebox, simpledialog


class MessageTemplateMixin:
    def _save_message_template(self):
        """현재 메시지 입력창 내용을 주제 이름으로 저장 (같은 이름이면 덮어쓰기)."""
        content = self.msg_text.get("1.0", "end-1c").strip()
        if not content:
            messagebox.showwarning("경고", "저장할 메시지 내용이 없습니다")
            return

        current = self._active_message_topic or ""
        topic = simpledialog.askstring(
            "메시지 저장",
            "저장할 주제(제목)를 입력하세요",
            initialvalue=current,
            parent=self.root,
        )
        if not topic:
            return
        topic = topic.strip()
        if not topic:
            return

        if topic in self.message_templates and topic != current and not messagebox.askyesno(
            "확인", f"'{topic}' 메시지가 이미 있습니다. 현재 내용으로 덮어쓰시겠습니까?"
        ):
            return

        self.message_templates[topic] = content
        self._active_message_topic = topic
        self._refresh_message_tabs()
        self._save_config(show_message=False)
        self.log(f"메시지 저장: {topic}")

    def _load_message_template(self, topic):
        """탭 클릭: 저장된 내용을 메시지 입력창에 즉시 채운다."""
        content = self.message_templates.get(topic)
        if content is None:
            return
        self.msg_text.delete("1.0", "end")
        self.msg_text.insert("1.0", content)
        self._active_message_topic = topic
        try:
            self._autosize_msg_text()
        except Exception:
            pass
        self._refresh_message_tabs()
        self.log(f"메시지 불러오기: {topic}")

    def _delete_message_template(self, topic):
        if topic not in self.message_templates:
            return
        if not messagebox.askyesno("확인", f"'{topic}' 메시지를 삭제하시겠습니까?"):
            return
        del self.message_templates[topic]
        if self._active_message_topic == topic:
            self._active_message_topic = None
        self._refresh_message_tabs()
        self._save_config(show_message=False)
        self.log(f"메시지 삭제: {topic}")

    def _refresh_message_tabs(self):
        """탭 UI 갱신 (저장/삭제/설정 불러오기 후 호출)."""
        strip = getattr(self, "msg_template_strip", None)
        if strip is None:
            return
        strip.set_topics(list(self.message_templates.keys()), active=self._active_message_topic)
