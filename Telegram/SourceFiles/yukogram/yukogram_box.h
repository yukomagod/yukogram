// This is the source code of Yukogram Desktop, a fork of AyuGram Desktop,
// which is a fork of Telegram Desktop.
//
// It is distributed under the GNU GPL v3 with the same terms as the code
// it is based on, see LICENSE and LEGAL in the repository root.
#pragma once

#include "boxes/abstract_box.h"
#include "yukogram/yukogram_brain.h"

namespace Ui {
class InputField;
} // namespace Ui

namespace Yukogram {

// The connection to the Yukogram brain: its address and, if needed, the token.
class SettingsBox final : public Ui::BoxContent {
public:
	SettingsBox(QWidget *, Fn<void(QString)> showMessage);

protected:
	void prepare() override;
	void setInnerFocus() override;
	void resizeEvent(QResizeEvent *e) override;

private:
	[[nodiscard]] BrainSettings read() const;
	void save();
	void check();

	Fn<void(QString)> _showMessage;
	object_ptr<Ui::InputField> _address;
	object_ptr<Ui::InputField> _token;

};

} // namespace Yukogram
