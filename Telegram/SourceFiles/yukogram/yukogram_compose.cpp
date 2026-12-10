// This is the source code of Yukogram Desktop, a fork of AyuGram Desktop,
// which is a fork of Telegram Desktop.
//
// It is distributed under the GNU GPL v3 with the same terms as the code
// it is based on, see LICENSE and LEGAL in the repository root.
#include "yukogram/yukogram_compose.h"

#include "data/data_peer.h"
#include "data/data_peer_id.h"
#include "rpl/event_stream.h"
#include "ui/effects/ripple_animation.h"
#include "ui/painter.h"
#include "ui/widgets/fields/input_field.h"
#include "ui/widgets/popup_menu.h"
#include "window/window_session_controller.h"
#include "yukogram/yukogram_bar.h"
#include "yukogram/yukogram_brain.h"
#include "yukogram/yukogram_chat.h"
#include "yukogram/yukogram_extra.h"
#include "yukogram/yukogram_events.h"
#include "yukogram/yukogram_settings.h"
#include "styles/style_chat_helpers.h"

namespace Yukogram {
namespace {

constexpr auto kGlyph = 0x2726; // BLACK FOUR POINTED STAR
constexpr auto kGlyphSize = 20;
constexpr auto kMenuTextLimit = 90;
constexpr auto kHintLimit = 500;
constexpr auto kDotSize = 8;

[[nodiscard]] rpl::event_stream<> &ChangesStream() {
	static auto stream = rpl::event_stream<>();
	return stream;
}

[[nodiscard]] QString MenuText(const QString &text) {
	auto result = text.simplified();
	if (result.size() > kMenuTextLimit) {
		result = result.left(kMenuTextLimit - 1) + QChar(0x2026);
	}
	// A single ampersand would make the next letter a hot key.
	return result.replace(QLatin1Char('&'), QStringLiteral("&&"));
}

} // namespace

rpl::producer<> SettingsChanges() {
	static const auto installed = [] {
		Brain::Instance().setObserver([] {
			ChangesStream().fire({});
		});
		return true;
	}();
	Q_UNUSED(installed);
	return ChangesStream().events();
}

SuggestButton::SuggestButton(QWidget *parent, const style::IconButton &st)
: RippleButton(parent, st.ripple)
, _st(st) {
	resize(_st.width, _st.height);
	setCursor(style::cur_pointer);
}

void SuggestButton::setBusy(bool busy) {
	if (_busy == busy) {
		return;
	}
	_busy = busy;
	update();
}

void SuggestButton::setReady(bool ready) {
	if (_ready == ready) {
		return;
	}
	_ready = ready;
	update();
}

void SuggestButton::paintEvent(QPaintEvent *e) {
	Painter p(this);
	PainterHighQualityEnabler hq(p);

	const auto over = isDown() || isOver() || forceRippled();
	paintRipple(p, _st.rippleAreaPosition);

	auto font = st::semiboldFont->f;
	font.setPixelSize(kGlyphSize);
	p.setFont(font);
	p.setPen(over ? st::historyComposeIconFgOver : st::historyComposeIconFg);
	p.setOpacity(_busy ? 0.4 : 1.);
	p.drawText(rect(), Qt::AlignCenter, QString(QChar(kGlyph)));
	if (_ready) {
		// The brain has prepared variants of an answer in this chat.
		p.setOpacity(1.);
		p.setPen(Qt::NoPen);
		p.setBrush(st::windowBgActive);
		p.drawEllipse(QRect(width() - kDotSize - 11, 11, kDotSize, kDotSize));
	}
}

void SuggestButton::onStateChanged(State was, StateChangeSource source) {
	RippleButton::onStateChanged(was, source);
	update();
}

QImage SuggestButton::prepareRippleMask() const {
	return Ui::RippleAnimation::EllipseMask(
		QSize(_st.rippleAreaSize, _st.rippleAreaSize));
}

QPoint SuggestButton::prepareRippleStartPosition() const {
	const auto result = mapFromGlobal(QCursor::pos()) - _st.rippleAreaPosition;
	const auto rect = QRect(0, 0, _st.rippleAreaSize, _st.rippleAreaSize);
	return rect.contains(result)
		? result
		: DisabledRippleStartPosition();
}

ComposeSuggest::ComposeSuggest(
	not_null<QWidget*> parent,
	not_null<Window::SessionController*> controller,
	not_null<Ui::InputField*> field,
	Fn<PeerData*()> peer)
: _controller(controller)
, _field(field)
, _peer(std::move(peer))
, _button(base::make_unique_q<SuggestButton>(
	parent,
	st::historyAttach)) {
	_button->hide();
	_button->setAccessibleName(QString::fromUtf8("Yukogram: подсказать ответ"));
	// Left click asks for variants, right click opens the mode and the tone.
	_button->setAcceptBoth(true);
	_button->clicks(
	) | rpl::on_next([=](Qt::MouseButton button) {
		if (button == Qt::RightButton) {
			openChat();
		} else {
			request(false);
		}
	}, _button->lifetime());
	auto bar = base::make_unique_q<AnswerBar>(
		parent,
		controller,
		field,
		_peer,
		crl::guard(this, [=](QString text) { insert(text); }),
		crl::guard(this, [=] { request(false); }));
	_bar = bar.get();
	_barOwner = std::move(bar);
	StartEvents();
	CheckStart(controller);
	ReadyChanges(
	) | rpl::on_next([=](QString) {
		updateReady();
	}, _button->lifetime());
}

ComposeSuggest::~ComposeSuggest() = default;

void ComposeSuggest::updateReady() {
	const auto peer = _peer();
	const auto chatId = peer ? BrainChatId(peer->id) : QString();
	_button->setReady(!chatId.isEmpty()
		&& Brain::Instance().ready(chatId).has_value());
	if (_bar) {
		_bar->refresh(!_button->isHidden());
	}
}

bool ComposeSuggest::setShown(bool shown) {
	updateReady();
	const auto enabled = shown && Brain::Instance().settings().enabled;
	if (_button->isHidden() == !enabled) {
		_bar->refresh(enabled);
		return false;
	}
	_button->setVisible(enabled);
	_bar->refresh(enabled);
	return true;
}

bool ComposeSuggest::shown() const {
	return !_button->isHidden();
}

int ComposeSuggest::width() const {
	return _button->width();
}

void ComposeSuggest::moveToRight(int right, int top) {
	_button->moveToRight(right, top);
}

void ComposeSuggest::request(bool fresh) {
	const auto peer = _peer();
	if (!peer) {
		return;
	}
	if (_busy) {
		_controller->showToast(
			QString::fromUtf8("Yukogram уже думает над ответом…"));
		return;
	}
	const auto chatId = BrainChatId(peer->id);
	if (chatId.isEmpty()) {
		return;
	}
	const auto peerId = peer->id;
	// What is typed in the field is what the user wants to say: the brain
	// writes it the way the user writes.
	const auto hint = _field->getLastText().trimmed().left(kHintLimit);
	if (!fresh && hint.isEmpty()) {
		// The brain has already prepared variants: no need to wait.
		if (const auto ready = Brain::Instance().ready(chatId)) {
			showSuggestion(peerId, *ready);
			return;
		}
	}
	_busy = true;
	_button->setBusy(true);
	Brain::Instance().suggest(chatId, hint, crl::guard(this, [=](Suggestion result) {
		_busy = false;
		_button->setBusy(false);
		const auto current = _peer();
		if (!current || current->id != peerId) {
			return; // The user went to another chat meanwhile.
		}
		if (!result.ok) {
			_controller->showToast(result.error);
			return;
		}
		showSuggestion(peerId, result);
	}));
}

void ComposeSuggest::showSuggestion(
		PeerId peerId,
		const Suggestion &result) {
	const auto summary = result.needsYou
		? (QString::fromUtf8("Лучше ответить самому")
			+ (result.reason.isEmpty()
				? QString()
				: QString::fromUtf8(": ") + result.reason))
		: QString();
	showVariants(peerId, summary, result.variants, result.promptId);
}

void ComposeSuggest::showVariants(
		PeerId peerId,
		const QString &summary,
		std::vector<QStringList> variants,
		const QString &promptId) {
	_menu = base::make_unique_q<Ui::PopupMenu>(_button.get());
	if (!summary.isEmpty()) {
		_menu->addAction(MenuText(QString(QChar(0x26A0)) + QLatin1Char(' ') + summary), [] {});
		_menu->addSeparator();
	}
	for (const auto &messages : variants) {
		const auto text = messages.join(QLatin1Char('\n'));
		_menu->addAction(MenuText(text), crl::guard(this, [=] {
			insert(text);
		}));
	}
	_menu->addSeparator();
	_menu->addAction(
		QString::fromUtf8("Ещё варианты"),
		crl::guard(this, [=] { request(true); }));
	_menu->addAction(
		QString::fromUtf8("Режим и тон этого чата…"),
		crl::guard(this, [=] { openChat(); }));
	if (!promptId.isEmpty()) {
		_menu->addAction(
			QString::fromUtf8("Почему так ответил"),
			crl::guard(this, [=] { ShowPromptBox(_controller, promptId); }));
	}
	_menu->addAction(
		QString::fromUtf8("Ответ не нужен"),
		crl::guard(this, [=] {
			DismissChat(_controller, BrainChatId(peerId));
			Brain::Instance().clearReady(BrainChatId(peerId));
			updateReady();
		}));
	_menu->addAction(
		QString::fromUtf8("Настроить Yukogram…"),
		crl::guard(this, [=] { openSettings(); }));
	_menu->popup(QCursor::pos());
}

void ComposeSuggest::insert(const QString &text) {
	if (const auto peer = _peer()) {
		Brain::Instance().clearReady(BrainChatId(peer->id));
		updateReady();
	}
	_field->setText(text);
	auto cursor = _field->textCursor();
	cursor.movePosition(QTextCursor::End);
	_field->setTextCursor(cursor);
	_field->setFocus();
}

void ComposeSuggest::openChat() {
	if (const auto peer = _peer()) {
		ShowChatBox(_controller, peer->id, peer->name());
	}
}

void ComposeSuggest::openSettings() {
	_controller->showSettings(Settings::YukogramId());
}

} // namespace Yukogram
