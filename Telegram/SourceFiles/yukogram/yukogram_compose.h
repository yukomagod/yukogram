// This is the source code of Yukogram Desktop, a fork of AyuGram Desktop,
// which is a fork of Telegram Desktop.
//
// It is distributed under the GNU GPL v3 with the same terms as the code
// it is based on, see LICENSE and LEGAL in the repository root.
#pragma once

#include "base/unique_qptr.h"
#include "base/weak_ptr.h"
#include "data/data_peer_id.h"
#include "rpl/producer.h"
#include "ui/widgets/buttons.h"
#include "yukogram/yukogram_brain.h"

class PeerData;

namespace Ui {
class InputField;
class PopupMenu;
} // namespace Ui

namespace Window {
class SessionController;
} // namespace Window

namespace Yukogram {

class AnswerBar;

// The star button by the message field.
class SuggestButton final : public Ui::RippleButton {
public:
	SuggestButton(QWidget *parent, const style::IconButton &st);

	void setBusy(bool busy);
	void setReady(bool ready);

protected:
	void paintEvent(QPaintEvent *e) override;
	void onStateChanged(State was, StateChangeSource source) override;

	[[nodiscard]] QImage prepareRippleMask() const override;
	[[nodiscard]] QPoint prepareRippleStartPosition() const override;

private:
	const style::IconButton &_st;
	bool _busy = false;
	bool _ready = false;

};

// Asks the Yukogram brain for variants of an answer in the open chat and puts
// the chosen one into the message field. HistoryWidget owns it and tells it
// when the field is shown and where to stand.
// Fires when the settings of the brain connection were saved.
[[nodiscard]] rpl::producer<> SettingsChanges();

class ComposeSuggest final : public base::has_weak_ptr {
public:
	ComposeSuggest(
		not_null<QWidget*> parent,
		not_null<Window::SessionController*> controller,
		not_null<Ui::InputField*> field,
		Fn<PeerData*()> peer);
	~ComposeSuggest();

	// Returns true when the button appeared or disappeared: the row of the
	// buttons by the field has to be laid out again then.
	bool setShown(bool shown);
	[[nodiscard]] bool shown() const;
	[[nodiscard]] int width() const;
	void moveToRight(int right, int top);

private:
	void request(bool fresh);
	void showSuggestion(PeerId peerId, const Suggestion &result);
	void updateReady();
	void showVariants(PeerId peerId, const QString &summary, std::vector<QStringList> variants, const QString &promptId = QString());
	void insert(const QString &text);
	void openChat();
	void openSettings();

	const not_null<Window::SessionController*> _controller;
	const not_null<Ui::InputField*> _field;
	const Fn<PeerData*()> _peer;
	const base::unique_qptr<SuggestButton> _button;
	base::unique_qptr<Ui::PopupMenu> _menu;
	base::unique_qptr<Ui::RpWidget> _barOwner;
	AnswerBar *_bar = nullptr;
	bool _busy = false;

};

} // namespace Yukogram
