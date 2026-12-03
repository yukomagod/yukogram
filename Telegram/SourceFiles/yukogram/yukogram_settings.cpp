// This is the source code of Yukogram Desktop, a fork of AyuGram Desktop,
// which is a fork of Telegram Desktop.
//
// It is distributed under the GNU GPL v3 with the same terms as the code
// it is based on, see LICENSE and LEGAL in the repository root.
#include "yukogram/yukogram_settings.h"

#include "ayu/ui/settings/ayu_builder.h"
#include "ayu/ui/settings/settings_ayu_utils.h"
#include "ayu/ui/settings/settings_main.h"
#include "boxes/abstract_box.h"
#include "settings/settings_builder.h"
#include "settings/settings_common.h"
#include "styles/style_menu_icons.h"
#include "styles/style_settings.h"
#include "ui/vertical_list.h"
#include "ui/widgets/buttons.h"
#include "ui/wrap/vertical_layout.h"
#include "window/window_session_controller.h"
#include "yukogram/yukogram_box.h"
#include "yukogram/yukogram_brain.h"
#include "yukogram/yukogram_window.h"

namespace Settings {

using namespace Builder;
using namespace AyuBuilder;

namespace {

void BuildBrain(SectionBuilder &builder) {
	auto ayu = AyuSectionBuilder(builder);
	const auto controller = builder.controller();

	builder.addSkip();
	builder.addButton({
		.id = u"yukogram/open"_q,
		.title = rpl::single(QString::fromUtf8("Открыть Yukogram")),
		.icon = { &st::menuIconFave },
		.onClick = [=] {
			Yukogram::ShowBrainWindow(controller);
		},
	});
	builder.addSkip();
	builder.addSubsectionTitle(
		rpl::single(QString::fromUtf8("Подсказки ответов")));

	ayu.addToggle({
		.id = u"yukogram/enabled"_q,
		.title = rpl::single(
			QString::fromUtf8("Кнопка ✦ у поля ввода")),
		.getter = [] {
			return Yukogram::Brain::Instance().settings().enabled;
		},
		.setter = [](bool value) {
			auto settings = Yukogram::Brain::Instance().settings();
			settings.enabled = value;
			Yukogram::Brain::Instance().saveSettings(settings);
		},
		.icon = { &st::menuIconFave },
	});
	builder.addButton({
		.id = u"yukogram/address"_q,
		.title = rpl::single(
			QString::fromUtf8("Адрес мозга и токен")),
		.icon = { &st::menuIconIpAddress },
		.label = rpl::single(
			Yukogram::Brain::Instance().settings().address),
		.onClick = [=] {
			controller->show(Box<Yukogram::SettingsBox>(
				[=](QString text) {
					controller->showToast(text);
				}));
		},
	});
	builder.addButton({
		.id = u"yukogram/check"_q,
		.title = rpl::single(QString::fromUtf8("Проверить связь")),
		.icon = { &st::menuIconLink },
		.onClick = [=] {
			controller->showToast(QString::fromUtf8("Проверяю связь…"));
			Yukogram::Brain::Instance().check(
				Yukogram::Brain::Instance().settings(),
				crl::guard(controller, [=](Yukogram::CheckResult result) {
					controller->showToast(result.text);
				}));
		},
	});

	builder.addSkip();
	builder.addDividerText(rpl::single(QString::fromUtf8(
		"Yukogram работает отдельной программой на этом компьютере и "
		"пишет в Telegram от вашего имени только по вашей команде. "
		"Кнопка ✦ просит у неё варианты ответа в открытом чате: если в "
		"поле ввода уже есть текст, он считается тем, что вы хотите "
		"сказать, и варианты пишутся в вашем стиле.")));
}

const auto kMeta = BuildHelper({
	.id = YukogramSection::Id(),
	.parentId = AyuMain::Id(),
	.title = QString::fromUtf8("Мозг"),
	.icon = &st::menuIconFave,
}, [](SectionBuilder &builder) {
	BuildBrain(builder);
});

} // namespace

rpl::producer<QString> YukogramSection::title() {
	return rpl::single(QString::fromUtf8("Мозг"));
}

YukogramSection::YukogramSection(
	QWidget *parent,
	not_null<Window::SessionController*> controller)
: Section(parent, controller) {
	setupContent();
}

void YukogramSection::setupContent() {
	const auto content = Ui::CreateChild<Ui::VerticalLayout>(this);
	build(content, kMeta.build);
	Ui::ResizeFitChild(this, content);
}

Type YukogramId() {
	return YukogramSection::Id();
}

} // namespace Settings
