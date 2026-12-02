// This is the source code of Yukogram Desktop, a fork of AyuGram Desktop,
// which is a fork of Telegram Desktop.
//
// It is distributed under the GNU GPL v3 with the same terms as the code
// it is based on, see LICENSE and LEGAL in the repository root.
#include "yukogram/yukogram_box.h"

#include "lang/lang_keys.h"
#include "styles/style_add_contact_box.h"
#include "styles/style_boxes.h"
#include "styles/style_layers.h"
#include "styles/style_widgets.h"
#include "ui/widgets/fields/input_field.h"

namespace Yukogram {

SettingsBox::SettingsBox(QWidget *, Fn<void(QString)> showMessage)
: _showMessage(std::move(showMessage))
, _address(
	this,
	st::defaultInputField,
	rpl::single(QString::fromUtf8("Адрес мозга Yukogram")),
	Brain::Instance().settings().address)
, _token(
	this,
	st::defaultInputField,
	rpl::single(QString::fromUtf8("Токен (пусто: брать у мозга самому)")),
	Brain::Instance().settings().token) {
}

void SettingsBox::prepare() {
	setTitle(rpl::single(QString::fromUtf8("Yukogram")));

	auto newHeight = st::contactPadding.top()
		+ _address->height()
		+ st::boxPadding.bottom()
		+ _token->height()
		+ st::boxPadding.bottom()
		+ st::contactPadding.bottom();
	setDimensions(st::boxWidth, newHeight);

	addLeftButton(
		rpl::single(QString::fromUtf8("Проверить связь")),
		[=] { check(); });
	addButton(tr::lng_settings_save(), [=] { save(); });
	addButton(tr::lng_cancel(), [=] { closeBox(); });

	_address->submits(
	) | rpl::on_next([=] {
		_token->setFocus();
	}, _address->lifetime());
	_token->submits(
	) | rpl::on_next([=] {
		save();
	}, _token->lifetime());
}

void SettingsBox::setInnerFocus() {
	_address->setFocusFast();
}

void SettingsBox::resizeEvent(QResizeEvent *e) {
	BoxContent::resizeEvent(e);

	const auto fieldWidth = width()
		- st::boxPadding.left()
		- st::newGroupInfoPadding.left()
		- st::boxPadding.right();
	const auto left = st::boxPadding.left() + st::newGroupInfoPadding.left();
	_address->resize(fieldWidth, _address->height());
	_address->moveToLeft(left, st::contactPadding.top());
	_token->resize(fieldWidth, _token->height());
	_token->moveToLeft(
		left,
		_address->y() + _address->height() + st::boxPadding.bottom());
}

BrainSettings SettingsBox::read() const {
	auto result = Brain::Instance().settings();
	result.enabled = true;
	result.address = _address->getLastText().trimmed();
	result.token = _token->getLastText().trimmed();
	return result;
}

void SettingsBox::save() {
	const auto settings = read();
	const auto problem = Brain::LoopbackError(settings.address);
	if (!problem.isEmpty()) {
		_address->showError();
		_showMessage(problem);
		return;
	}
	Brain::Instance().saveSettings(settings);
	_showMessage(QString::fromUtf8("Настройки Yukogram сохранены."));
	closeBox();
}

void SettingsBox::check() {
	const auto settings = read();
	_showMessage(QString::fromUtf8("Проверяю связь…"));
	Brain::Instance().check(settings, crl::guard(this, [=](CheckResult result) {
		_showMessage(result.text);
	}));
}

} // namespace Yukogram
