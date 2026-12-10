// This is the source code of Yukogram Desktop, a fork of AyuGram Desktop,
// which is a fork of Telegram Desktop.
//
// It is distributed under the GNU GPL v3 with the same terms as the code
// it is based on, see LICENSE and LEGAL in the repository root.
#include "yukogram/yukogram_bar.h"

#include "data/data_peer.h"
#include "ui/painter.h"
#include "ui/widgets/buttons.h"
#include "ui/widgets/fields/input_field.h"
#include "window/window_session_controller.h"
#include "yukogram/yukogram_chat.h"
#include "styles/palette.h"
#include "styles/style_basic.h"
#include "styles/style_widgets.h"

#include <QtCore/QDateTime>

#include <cmath>

namespace Yukogram {
namespace {

constexpr auto kBarHeight = 34;
constexpr auto kPadding = 12;
constexpr auto kGap = 14;
constexpr auto kTextLimit = 120;
constexpr auto kTickMs = 500;

[[nodiscard]] QString OneLine(QString text) {
	text = text.simplified();
	if (text.size() > kTextLimit) {
		text = text.left(kTextLimit - 1) + QChar(0x2026);
	}
	return text;
}

[[nodiscard]] double NowSeconds() {
	return double(QDateTime::currentMSecsSinceEpoch()) / 1000.;
}

} // namespace

AnswerBar::AnswerBar(
	not_null<QWidget*> parent,
	not_null<Window::SessionController*> controller,
	not_null<Ui::InputField*> field,
	Fn<PeerData*()> peer,
	Fn<void(QString)> insert,
	Fn<void()> showVariants)
: RpWidget(parent)
, _controller(controller)
, _field(field)
, _peer(std::move(peer))
, _insert(std::move(insert))
, _showVariants(std::move(showVariants))
, _timer([=] { tick(); }) {
	hide();
	_first = Ui::CreateChild<Ui::LinkButton>(this, QString(), st::defaultLinkButton);
	_second = Ui::CreateChild<Ui::LinkButton>(this, QString(), st::defaultLinkButton);
	_third = Ui::CreateChild<Ui::LinkButton>(this, QString(), st::defaultLinkButton);

	_first->setClickedCallback([=] {
		if (_mode == Mode::Job) {
			editJob();
		} else if (_mode == Mode::Ready && !_ready.variants.empty()) {
			const auto text = _ready.variants.front().join(QLatin1Char('\n'));
			_insert(text);
		}
	});
	_second->setClickedCallback([=] {
		if (_mode == Mode::Job) {
			jobAction(QStringLiteral("now"), false);
		} else if (_mode == Mode::Ready) {
			_showVariants();
		}
	});
	_third->setClickedCallback([=] {
		if (_mode == Mode::Job) {
			jobAction(QStringLiteral("cancel"), false);
		} else if (_mode == Mode::Ready) {
			_dismissed = suggestionKey();
			refresh(_allowed);
		}
	});

	// Stands right above the message field, as wide as the chat.
	_field->geometryValue(
	) | rpl::on_next([=](QRect) {
		place();
	}, lifetime());
	_field->changes(
	) | rpl::on_next([=] {
		if (_mode == Mode::Ready || _mode == Mode::None) {
			refresh(_allowed);
		}
	}, lifetime());
}

void AnswerBar::place() {
	const auto parent = parentWidget();
	if (!parent) {
		return;
	}
	const auto top = _field->y() - kBarHeight;
	setGeometry(0, top, parent->width(), kBarHeight);
	raise();
}

QString AnswerBar::suggestionKey() const {
	return _chatId
		+ QLatin1Char('|')
		+ (_ready.variants.empty()
			? QString()
			: _ready.variants.front().join(QLatin1Char('\n')));
}

void AnswerBar::refresh(bool allowed) {
	_allowed = allowed;
	const auto peer = _peer();
	_chatId = peer ? BrainChatId(peer->id) : QString();
	auto mode = Mode::None;
	if (allowed && !_chatId.isEmpty()) {
		if (const auto job = Brain::Instance().pendingJob(_chatId)) {
			_job = *job;
			mode = Mode::Job;
		} else if (const auto ready = Brain::Instance().ready(_chatId)) {
			_ready = *ready;
			if (_field->getLastText().trimmed().isEmpty()
				&& suggestionKey() != _dismissed) {
				mode = Mode::Ready;
			}
		}
	}
	_mode = mode;
	if (_mode == Mode::None) {
		_timer.cancel();
		hide();
		return;
	}
	if (_mode == Mode::Job) {
		_first->setText(QString::fromUtf8("Изменить"));
		_second->setText(QString::fromUtf8("Отправить сейчас"));
		_third->setText(QString::fromUtf8("Отменить"));
		_first->show();
		if (!_timer.isActive()) {
			_timer.callEach(kTickMs);
		}
	} else {
		_timer.cancel();
		_first->setText(QString::fromUtf8("Вставить"));
		_first->setVisible(!_ready.needsYou);
		_second->setText(QString::fromUtf8("Варианты"));
		_third->setText(QString::fromUtf8("Скрыть"));
	}
	_second->show();
	_third->show();
	layoutButtons();
	place();
	show();
	update();
}

void AnswerBar::tick() {
	if (_mode != Mode::Job) {
		return;
	}
	if (NowSeconds() > _job.sendAt + 15.) {
		// The brain has not told that it is done: do not keep a stale strip.
		Brain::Instance().clearPending(_chatId);
		refresh(_allowed);
		return;
	}
	update();
}

QString AnswerBar::statusText() const {
	if (_mode == Mode::Job) {
		const auto left = int(std::ceil(_job.sendAt - NowSeconds()));
		const auto text = OneLine(_job.messages.join(QStringLiteral(" / ")));
		const auto head = (left > 0)
			? QString::fromUtf8("Ответ уйдёт через %1 с").arg(left)
			: QString::fromUtf8("Ответ отправляется");
		return head + QString::fromUtf8(": «") + text + QString::fromUtf8("»");
	}
	if (_ready.needsYou) {
		return QString::fromUtf8("Yukogram: лучше ответить самому")
			+ (_ready.reason.isEmpty()
				? QString()
				: QString::fromUtf8(": ") + OneLine(_ready.reason));
	}
	const auto first = _ready.variants.empty()
		? QString()
		: OneLine(_ready.variants.front().join(QStringLiteral(" / ")));
	return QString::fromUtf8("Yukogram подготовил ответ: «")
		+ first
		+ QString::fromUtf8("»");
}

void AnswerBar::layoutButtons() {
	auto right = width() - kPadding;
	const auto top = (kBarHeight - _third->height()) / 2;
	for (const auto button : { _third, _second, _first }) {
		if (button->isHidden()) {
			continue;
		}
		button->moveToLeft(right - button->width(), top, width());
		right -= button->width() + kGap;
	}
}

void AnswerBar::resizeEvent(QResizeEvent *e) {
	layoutButtons();
}

void AnswerBar::paintEvent(QPaintEvent *e) {
	if (_mode == Mode::None) {
		return;
	}
	auto p = QPainter(this);
	p.fillRect(rect(), st::windowBg);
	p.fillRect(0, 0, width(), st::lineWidth, st::shadowFg);
	auto left = width();
	for (const auto button : { _first, _second, _third }) {
		if (!button->isHidden()) {
			left = std::min(left, button->x());
		}
	}
	const auto available = std::max(left - kGap - kPadding, 0);
	p.setFont(st::normalFont);
	p.setPen(st::windowFg);
	const auto text = st::normalFont->elided(statusText(), available);
	p.drawText(
		QRect(kPadding, 0, available, kBarHeight),
		Qt::AlignVCenter | Qt::AlignLeft,
		text);
}

void AnswerBar::jobAction(const QString &action, bool toField) {
	if (_busy || _mode != Mode::Job) {
		return;
	}
	_busy = true;
	const auto chatId = _chatId;
	const auto messages = _job.messages;
	const auto id = _job.id;
	Brain::Instance().jobAction(id, action, crl::guard(this, [=](ApiResult result) {
		_busy = false;
		if (!result.ok) {
			// Already sent or cancelled: just take the strip away.
			if (!result.error.contains(QString::fromUtf8("уже"))) {
				_controller->showToast(result.error);
			}
		} else if (toField) {
			_insert(messages.join(QLatin1Char('\n')));
		}
		Brain::Instance().clearPending(chatId);
		refresh(_allowed);
	}));
}

void AnswerBar::editJob() {
	jobAction(QStringLiteral("cancel"), true);
}

} // namespace Yukogram
