"""AI 聊天窗口。

功能：
- 消息气泡列表（用户右对齐主色，助手左对齐灰卡）；
- 工作线程调用 LLM（QThread），UI 不阻塞，发送中禁用输入；
- 自然语言建任务联动：发送时经 IntentParser 解析，
  命中 create_task 意图自动调用 TaskManager 创建任务并在回复中确认。
"""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QThread, Signal
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ai.agent import Agent
from ai.context import ChatContext
from ai.intent_parser import IntentParser
from ai.llm_client import LLMClient, LLMNotConfiguredError
from ai.memory import MemoryStore
from core.task_manager import TaskManager


class ChatWorker(QThread):
    """后台工作线程：意图解析（可能走 LLM 网络）+ 聊天，不阻塞 UI。"""

    reply_ready = Signal(str, bool)  # (回复文本, 是否成功)

    def __init__(
        self,
        llm: LLMClient,
        messages: list[dict[str, str]],
        user_text: str = "",
        intent_parser=None,    # noqa: ANN001  # IntentParser
        task_manager=None,     # noqa: ANN001  # TaskManager
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._llm = llm
        self._messages = messages
        self._user_text = user_text
        self._intent_parser = intent_parser
        self._task_manager = task_manager

    def run(self) -> None:
        # 意图解析（含 LLM 网络调用）在工作线程执行，UI 不会因网络卡死
        task_note = self._resolve_intent()
        try:
            reply = self._llm.chat(self._messages)
            self.reply_ready.emit(reply + task_note, True)
        except LLMNotConfiguredError as exc:
            self.reply_ready.emit(
                f"⚠️ {exc}\n请在 config/config.yaml 的 ai.api_key 填入 DeepSeek API Key 后重启。"
                + task_note,
                False,
            )
        except Exception as exc:  # noqa: BLE001  # 网络/解析错误统一反馈
            self.reply_ready.emit(f"⚠️ AI 调用失败：{exc}" + task_note, False)

    def _resolve_intent(self) -> str:
        """线程内意图解析；命中建任务则创建并返回确认文本（解析失败不阻断聊天）。"""
        if not (self._intent_parser and self._user_text):
            return ""
        try:
            intent = self._intent_parser.parse(self._user_text)
            if intent.should_create_task:
                task = self._task_manager.create(
                    title=intent.task or self._user_text,
                    content=intent.content or "",
                    category=intent.category or "学习",
                    priority=intent.priority or 2,
                    due_at=intent.due_at,
                    remind_at=intent.remind_at,
                )
                time_text = f"，提醒 {task.remind_at:%H:%M}" if task.remind_at else ""
                return f"\n\n✅ 已自动创建任务「{task.title}」{time_text}"
        except Exception:  # noqa: BLE001  # 解析/建任务失败不阻断聊天
            pass
        return ""


class AgentWorker(QThread):
    """后台执行 Agent 任务的工作线程。"""

    result_ready = Signal(str, bool)

    def __init__(self, agent: Agent, user_input: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._agent = agent
        self._input = user_input

    def run(self) -> None:
        try:
            result = self._agent.run(self._input)
            text = result.answer
            if result.steps:
                lines = [f"· {s.tool}({s.args}) → {s.result}" for s in result.steps]
                text += "\n\n" + "\n".join(lines)
            self.result_ready.emit(text, result.ok)
        except Exception as exc:  # noqa: BLE001
            self.result_ready.emit(f"⚠️ Agent 执行失败：{exc}", False)


class ChatView(QWidget):
    """AI 聊天面板（主窗口「AI 聊天」页）。

    普通模式：直接与 LLM 对话 + 意图解析自动建任务；
    Agent 模式：由 Agent 规划并调用任务/日历/文件工具完成任务。
    """

    def __init__(
        self,
        llm: LLMClient,
        intent_parser: IntentParser,
        task_manager: TaskManager,
        agent: Agent | None = None,
        memory: MemoryStore | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.llm = llm
        self.intent_parser = intent_parser
        self.task_manager = task_manager
        self.agent = agent
        self.memory = memory
        # 有界对话上下文：Token 预算内滑动窗口，防止历史无限膨胀
        self._ctx = ChatContext()
        self._worker: QThread | None = None
        self._build_ui()
        self._append_message("助手", "你好，我是 Lumi ✦\n可以问我任何问题，也可以说\"晚上8点提醒我学习SpringBoot\"让我帮你建任务。\n勾选「Agent」可让我自动规划并调用工具完成任务。")

    # ---- UI ----
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 12, 20, 16)
        layout.setSpacing(10)

        header = QHBoxLayout()
        title = QLabel("🤖 AI 助手")
        title.setObjectName("PageTitle")
        header.addWidget(title)
        header.addStretch(1)

        self.agent_check = QCheckBox("🤖 Agent")
        self.agent_check.setObjectName("SettingCheck")
        self.agent_check.setToolTip("Agent 模式：自动规划并调用任务/日历/文件工具")
        header.addWidget(self.agent_check)

        status = QLabel("已连接" if self.llm.is_configured() else "未配置 API Key")
        status.setObjectName("ChatStatus")
        header.addWidget(status)
        layout.addLayout(header)

        self.message_list = QListWidget()
        self.message_list.setObjectName("ChatList")
        self.message_list.setVerticalScrollMode(
            QListWidget.ScrollMode.ScrollPerPixel
        )
        layout.addWidget(self.message_list, 1)

        # 输入区
        input_row = QHBoxLayout()
        input_row.setSpacing(8)
        self.input_edit = QTextEdit()
        self.input_edit.setObjectName("ChatInput")
        self.input_edit.setPlaceholderText("输入消息，Ctrl+Enter 发送…")
        self.input_edit.setFixedHeight(72)
        self.input_edit.setAcceptRichText(False)
        self.input_edit.keyPressEvent = self._on_input_key
        input_row.addWidget(self.input_edit, 1)

        self.send_btn = QPushButton("发送")
        self.send_btn.setObjectName("PrimaryButton")
        self.send_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.send_btn.clicked.connect(self._send)
        input_row.addWidget(self.send_btn)
        layout.addLayout(input_row)

    # ---- 消息渲染 ----
    def _append_message(self, role: str, text: str) -> None:
        """追加一条消息气泡。role: 用户 / 助手 / 系统。"""
        item = QListWidgetItem()
        bubble = QLabel(text)
        bubble.setObjectName(
            "UserBubble" if role == "用户" else "AssistantBubble" if role == "助手" else "SystemBubble"
        )
        bubble.setWordWrap(True)
        bubble.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        max_width = max(320, self.message_list.viewport().width() * 3 // 4)
        item.setSizeHint(bubble.sizeHint().boundedTo(QSize(max_width, 4096)))
        # 用户消息右对齐
        if role == "用户":
            item.setTextAlignment(Qt.AlignmentFlag.AlignRight)
        self.message_list.addItem(item)
        self.message_list.setItemWidget(item, bubble)
        self.message_list.scrollToBottom()

    # ---- 交互 ----
    def _on_input_key(self, event) -> None:  # noqa: ANN001
        """Ctrl+Enter 发送。"""
        from PySide6.QtGui import QKeyEvent

        if event.key() == Qt.Key.Key_Return and event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self._send()
            event.accept()
            return
        QTextEdit.keyPressEvent(self.input_edit, event)

    def _send(self) -> None:
        text = self.input_edit.toPlainText().strip()
        if not text or self._worker is not None:
            return
        self.input_edit.clear()

        self._append_message("用户", text)
        self._ctx.add_user(text)

        # 启动工作线程（Agent 模式或普通聊天）；意图解析在线程内完成，不阻塞 UI
        self._set_busy(True)
        if self.agent is not None and self.agent_check.isChecked():
            worker: QThread = AgentWorker(self.agent, text, parent=self)
        else:
            # 长期记忆注入（有界文本块，控制 Token 消耗）
            memory_block = (
                self.memory.build_memory_block() if self.memory is not None else None
            )
            worker = ChatWorker(
                self.llm,
                self._ctx.build(memory_block=memory_block),
                user_text=text,
                intent_parser=self.intent_parser,
                task_manager=self.task_manager,
                parent=self,
            )
        if isinstance(worker, AgentWorker):
            worker.result_ready.connect(self._on_reply)
        else:
            worker.reply_ready.connect(self._on_reply)
        worker.finished.connect(self._on_worker_finished)
        self._worker = worker
        worker.start()

    def _on_reply(self, reply: str, ok: bool) -> None:
        """收到回复（已含工作线程生成的任务确认文本）。"""
        self._ctx.add_assistant(reply)
        self._append_message("助手", reply)

    def _on_worker_finished(self) -> None:
        self._worker = None
        self._set_busy(False)

    def _set_busy(self, busy: bool) -> None:
        """发送中禁用输入。"""
        self.send_btn.setEnabled(not busy)
        self.send_btn.setText("思考中…" if busy else "发送")
        self.input_edit.setEnabled(not busy)
