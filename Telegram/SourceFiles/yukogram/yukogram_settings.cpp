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
#include "rpl/variable.h"
#include "ui/wrap/vertical_layout.h"
#include "window/window_session_controller.h"
#include "yukogram/yukogram_box.h"
#include "yukogram/yukogram_boxes.h"
#include "yukogram/yukogram_claude.h"
#include "yukogram/yukogram_extra.h"
#include "yukogram/yukogram_guard.h"
#include "yukogram/yukogram_more.h"
#include "yukogram/yukogram_tools.h"
#include "yukogram/yukogram_brain.h"

#include <QtCore/QJsonObject>

namespace Settings {

using namespace Builder;
using namespace AyuBuilder;

namespace {

struct BrainState {
	rpl::variable<QString> version;
	rpl::variable<QString> style;
	rpl::variable<QString> ai;
	rpl::variable<QString> limit;
	rpl::variable<QString> pause;
	bool paused = false;
};

// What the brain says about itself: its version, how much it has learned
// from the user's chats, the AI it uses, the limit of requests and the pause.
void BuildStatus(SectionBuilder &builder) {
	const auto controller = builder.controller();
	builder.add([=](const BuildContext &ctx) {
		v::match(ctx, [&](const WidgetContext &wctx) {
			const auto container = wctx.container;
			const auto state
				= container->lifetime().make_state<BrainState>();
			const auto waiting = QString::fromUtf8("…");
			state->version = waiting;
			state->style = waiting;
			state->ai = waiting;
			state->limit = waiting;
			state->pause = waiting;

			Ui::AddSubsectionTitle(
				container,
				rpl::single(QString::fromUtf8("Состояние")));
			AddButtonWithLabel(
				container,
				rpl::single(QString::fromUtf8("Мозг")),
				state->version.value(),
				st::settingsButtonNoIcon);
			AddButtonWithLabel(
				container,
				rpl::single(QString::fromUtf8("Выученный стиль")),
				state->style.value(),
				st::settingsButtonNoIcon);
			AddButtonWithLabel(
				container,
				rpl::single(QString::fromUtf8("ИИ")),
				state->ai.value(),
				st::settingsButtonNoIcon);
			AddButtonWithLabel(
				container,
				rpl::single(QString::fromUtf8("Запросов к ИИ сегодня")),
				state->limit.value(),
				st::settingsButtonNoIcon);
			AddButtonWithLabel(
				container,
				rpl::single(QString::fromUtf8("Пауза Yukogram")),
				state->pause.value(),
				st::settingsButtonNoIcon
			)->setClickedCallback(crl::guard(container, [=] {
				auto body = QJsonObject();
				body.insert(QStringLiteral("paused"), !state->paused);
				Yukogram::Brain::Instance().post(
					QStringLiteral("/api/pause"),
					body,
					crl::guard(container, [=](Yukogram::ApiResult result) {
						if (!result.ok) {
							controller->showToast(result.error);
							return;
						}
						state->paused = result.object.value(
							QStringLiteral("settings")).toObject().value(
								QStringLiteral("paused")).toBool();
						state->pause = QString::fromUtf8(state->paused
							? "на паузе"
							: "работает");
					}));
			}));
			AddButtonWithLabel(
				container,
				rpl::single(QString::fromUtf8("Обещания и напоминания")),
				rpl::single(QString()),
				st::settingsButtonNoIcon
			)->setClickedCallback([=] {
				Yukogram::ShowPromisesBox(controller);
			});
			AddButtonWithLabel(
				container,
				rpl::single(QString::fromUtf8("Настройки мозга")),
				rpl::single(QString::fromUtf8("варианты, авто, защита, лимиты")),
				st::settingsButtonNoIcon
			)->setClickedCallback([=] {
				Yukogram::ShowBrainSettingsBox(controller);
			});
			AddButtonWithLabel(
				container,
				rpl::single(QString::fromUtf8("Обучение стилю")),
				rpl::single(QString::fromUtf8("дообучить, портрет")),
				st::settingsButtonNoIcon
			)->setClickedCallback([=] {
				Yukogram::ShowStyleBox(controller);
			});
			AddButtonWithLabel(
				container,
				rpl::single(QString::fromUtf8("Чему учиться")),
				rpl::single(QString::fromUtf8("выбрать чаты")),
				st::settingsButtonNoIcon
			)->setClickedCallback([=] {
				Yukogram::ShowLearnBox(controller);
			});
			AddButtonWithLabel(
				container,
				rpl::single(QString::fromUtf8("Статистика")),
				rpl::single(QString::fromUtf8("по переписке")),
				st::settingsButtonNoIcon
			)->setClickedCallback([=] {
				Yukogram::ShowStatsBox(controller);
			});
			AddButtonWithLabel(
				container,
				rpl::single(QString::fromUtf8("ИИ и ключи")),
				rpl::single(QString::fromUtf8("подписка, ключ API")),
				st::settingsButtonNoIcon
			)->setClickedCallback([=] {
				Yukogram::ShowAiBox(controller);
			});
			AddButtonWithLabel(
				container,
				rpl::single(QString::fromUtf8("Telegram мозга")),
				rpl::single(QString::fromUtf8("вход, код, выход")),
				st::settingsButtonNoIcon
			)->setClickedCallback([=] {
				Yukogram::ShowTelegramBox(controller);
			});
			AddButtonWithLabel(
				container,
				rpl::single(QString::fromUtf8("Собеседники")),
				rpl::single(QString::fromUtf8("карточки")),
				st::settingsButtonNoIcon
			)->setClickedCallback([=] {
				Yukogram::ShowPeopleBox(controller);
			});
			AddButtonWithLabel(
				container,
				rpl::single(QString::fromUtf8("Источники стиля")),
				rpl::single(QString::fromUtf8("выгрузка, портрет, убрать")),
				st::settingsButtonNoIcon
			)->setClickedCallback([=] {
				Yukogram::ShowStyleToolsBox(controller);
			});
			AddButtonWithLabel(
				container,
				rpl::single(QString::fromUtf8("Проверить ИИ на примере")),
				rpl::single(QString::fromUtf8("песочница")),
				st::settingsButtonNoIcon
			)->setClickedCallback([=] {
				Yukogram::ShowSandboxBox(controller);
			});
			AddButtonWithLabel(
				container,
				rpl::single(QString::fromUtf8("Данные и прочее")),
				rpl::single(QString::fromUtf8("копии, голосовые, справка")),
				st::settingsButtonNoIcon
			)->setClickedCallback([=] {
				Yukogram::ShowDataBox(controller);
			});
			AddButtonWithLabel(
				container,
				rpl::single(QString::fromUtf8("Claude и лимиты")),
				rpl::single(QString::fromUtf8("тариф, 5 часов, неделя")),
				st::settingsButtonNoIcon
			)->setClickedCallback([=] {
				Yukogram::ShowClaudeBox(controller);
			});
			AddButtonWithLabel(
				container,
				rpl::single(QString::fromUtf8("Проверить файл с компьютера")),
				rpl::single(QString::fromUtf8("выбрать файл")),
				st::settingsButtonNoIcon
			)->setClickedCallback([=] {
				Yukogram::CheckFileFromDisk(controller);
			});
			AddButtonWithLabel(
				container,
				rpl::single(QString::fromUtf8("Недавние загрузки")),
				rpl::single(QString::fromUtf8("проверить файл из папки")),
				st::settingsButtonNoIcon
			)->setClickedCallback([=] {
				Yukogram::ShowDownloadsBox(controller);
			});
			AddButtonWithLabel(
				container,
				rpl::single(QString::fromUtf8("Анализатор файлов")),
				rpl::single(QString::fromUtf8("чему научился, базы")),
				st::settingsButtonNoIcon
			)->setClickedCallback([=] {
				Yukogram::ShowAnalyzerBox(controller);
			});
			AddButtonWithLabel(
				container,
				rpl::single(QString::fromUtf8("Проверить ссылку")),
				rpl::single(QString::fromUtf8("адрес и подмена текста")),
				st::settingsButtonNoIcon
			)->setClickedCallback([=] {
				Yukogram::ShowLinkCheckBox(controller);
			});
			AddButtonWithLabel(
				container,
				rpl::single(QString::fromUtf8("Сохранённые сообщения")),
				rpl::single(QString::fromUtf8("удалённые и изменённые")),
				st::settingsButtonNoIcon
			)->setClickedCallback([=] {
				Yukogram::ShowArchiveBox(controller);
			});
			AddButtonWithLabel(
				container,
				rpl::single(QString::fromUtf8("Итоги дня")),
				rpl::single(QString()),
				st::settingsButtonNoIcon
			)->setClickedCallback([=] {
				Yukogram::ShowDigestBox(controller);
			});
			AddButtonWithLabel(
				container,
				rpl::single(QString::fromUtf8("Проверка файлов")),
				rpl::single(QString::fromUtf8("история")),
				st::settingsButtonNoIcon
			)->setClickedCallback([=] {
				Yukogram::ShowFilesBox(controller);
			});
			AddButtonWithLabel(
				container,
				rpl::single(QString::fromUtf8("Защита аккаунта")),
				rpl::single(QString::fromUtf8("устройства, код входа")),
				st::settingsButtonNoIcon
			)->setClickedCallback([=] {
				Yukogram::ShowProtectBox(controller);
			});
			AddButtonWithLabel(
				container,
				rpl::single(QString::fromUtf8("Тоны ответа")),
				rpl::single(QString()),
				st::settingsButtonNoIcon
			)->setClickedCallback([=] {
				Yukogram::ShowTonesBox(controller);
			});
			AddButtonWithLabel(
				container,
				rpl::single(QString::fromUtf8("Журнал действий")),
				rpl::single(QString()),
				st::settingsButtonNoIcon
			)->setClickedCallback([=] {
				Yukogram::ShowJournalBox(controller);
			});

			Yukogram::Brain::Instance().get(
				QStringLiteral("/api/state"),
				crl::guard(container, [=](Yukogram::ApiResult result) {
					if (!result.ok) {
						const auto text = QString::fromUtf8("нет связи");
						state->version = text;
						state->style = text;
						state->ai = text;
						state->limit = text;
						state->pause = text;
						return;
					}
					const auto &object = result.object;
					state->version = QString::fromUtf8("версия ")
						+ object.value(QStringLiteral("version")).toString();

					const auto style = object.value(
						QStringLiteral("style")).toObject();
					const auto styleError = style.value(
						QStringLiteral("error")).toString();
					if (!styleError.isEmpty()) {
						state->style = styleError;
					} else if (style.value(QStringLiteral("loading")).toBool()) {
						state->style = QString::fromUtf8("читает переписки…");
					} else {
						state->style = QString::fromUtf8(
							"%1 сообщений из %2 чатов%3"
						).arg(style.value(QStringLiteral("messages")).toInt()
						).arg(style.value(QStringLiteral("chats")).toInt()
						).arg(style.value(QStringLiteral("profile")).toBool()
							? QString::fromUtf8(", портрет есть")
							: QString());
					}

					const auto ai = object.value(QStringLiteral("ai")).toObject();
					state->ai = QString::fromUtf8(
						ai.value(QStringLiteral("ready")).toBool()
							? "готов, "
							: "не готов, "
					) + ai.value(QStringLiteral("provider")).toString()
						+ QLatin1Char(' ')
						+ ai.value(QStringLiteral("model")).toString();

					const auto limit = object.value(
						QStringLiteral("limit")).toObject();
					state->limit = QString::fromUtf8("%1 из %2"
					).arg(limit.value(QStringLiteral("today")).toInt()
					).arg(limit.value(QStringLiteral("max")).toInt());

					state->paused = object.value(
						QStringLiteral("settings")).toObject().value(
							QStringLiteral("paused")).toBool();
					state->pause = QString::fromUtf8(state->paused
						? "на паузе"
						: "работает");
				}));
		}, [&](const SearchContext &) {
		});
	});
	builder.addSkip();
}

void BuildBrain(SectionBuilder &builder) {
	auto ayu = AyuSectionBuilder(builder);
	const auto controller = builder.controller();

	builder.addSkip();
	BuildStatus(builder);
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
