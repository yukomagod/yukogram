// This is the source code of Yukogram Desktop, a fork of AyuGram Desktop,
// which is a fork of Telegram Desktop.
//
// It is distributed under the GNU GPL v3 with the same terms as the code
// it is based on, see LICENSE and LEGAL in the repository root.
#pragma once

#include "base/timer.h"
#include "base/unique_qptr.h"
#include "ui/rp_widget.h"
#include "yukogram/yukogram_brain.h"

class PeerData;

namespace Ui {
class InputField;
class LinkButton;
} // namespace Ui

namespace Window {
class SessionController;
} // namespace Window

namespace Yukogram {

// A strip above the message field of the open chat. It shows either an
// answer the brain is going to send by itself (with the time left and the
// buttons "Edit", "Send now", "Cancel"), or the answer the brain has
// prepared for the last incoming message (so that it is seen without
// pressing the star).
class AnswerBar final : public Ui::RpWidget {
public:
	AnswerBar(
		not_null<QWidget*> parent,
		not_null<Window::SessionController*> controller,
		not_null<Ui::InputField*> field,
		Fn<PeerData*()> peer,
		Fn<void(QString)> insert,
		Fn<void()> showVariants);

	// Reads what the brain knows about the open chat.
	void refresh(bool allowed);

protected:
	void paintEvent(QPaintEvent *e) override;
	void resizeEvent(QResizeEvent *e) override;

private:
	enum class Mode {
		None,
		Job,
		Ready,
	};

	void layoutButtons();
	void place();
	void tick();
	void editJob();
	void jobAction(const QString &action, bool toField);
	[[nodiscard]] QString suggestionKey() const;
	[[nodiscard]] QString statusText() const;

	const not_null<Window::SessionController*> _controller;
	const not_null<Ui::InputField*> _field;
	const Fn<PeerData*()> _peer;
	const Fn<void(QString)> _insert;
	const Fn<void()> _showVariants;

	Mode _mode = Mode::None;
	QString _chatId;
	PendingJob _job;
	Suggestion _ready;
	QString _dismissed;
	bool _busy = false;
	bool _allowed = false;
	base::Timer _timer;
	Ui::LinkButton *_first = nullptr;
	Ui::LinkButton *_second = nullptr;
	Ui::LinkButton *_third = nullptr;

};

} // namespace Yukogram
