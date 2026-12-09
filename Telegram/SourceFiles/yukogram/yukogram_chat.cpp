// This is the source code of Yukogram Desktop, a fork of AyuGram Desktop,
// which is a fork of Telegram Desktop.
//
// It is distributed under the GNU GPL v3 with the same terms as the code
// it is based on, see LICENSE and LEGAL in the repository root.
#include "yukogram/yukogram_chat.h"

#include "data/data_peer.h"
#include "data/data_session.h"
#include "main/main_session.h"
#include "lang/lang_keys.h"
#include "styles/style_layers.h"
#include "styles/style_menu_icons.h"
#include "styles/style_settings.h"
#include "ui/layers/generic_box.h"
#include "ui/vertical_list.h"
#include "ui/widgets/checkbox.h"
#include "ui/wrap/vertical_layout.h"
#include "window/window_session_controller.h"
#include "ui/widgets/popup_menu.h"
#include "yukogram/yukogram_boxes.h"
#include "yukogram/yukogram_guard.h"
#include "yukogram/yukogram_brain.h"
#include "yukogram/yukogram_tools.h"
#include "yukogram/yukogram_window.h"

namespace Yukogram {
namespace {

struct Mode {
	QString id;
	QString label;
};

[[nodiscard]] std::vector<Mode> Modes() {
	return {
		{
			QStringLiteral("off"),
			QString::fromUtf8("Выкл: Yukogram молчит, пишете только вы"),
		},
		{
			QStringLiteral("suggest"),
			QString::fromUtf8("Подсказки: предлагает варианты ответа"),
		},
		{
			QStringLiteral("auto"),
			QString::fromUtf8(
				"Авто: отвечает сам, но зовёт вас, если речь о деньгах, "
				"встречах или чём-то серьёзном"),
		},
	};
}

void FillChatBox(
		not_null<Ui::GenericBox*> box,
		not_null<Window::SessionController*> controller,
		QString chatId,
		QString title,
		ChatConfig config,
		std::vector<Tone> tones) {
	box->setTitle(rpl::single(title.isEmpty()
		? QString::fromUtf8("Yukogram")
		: QString::fromUtf8("Yukogram: ") + title));

	const auto layout = box->verticalLayout();
	const auto modes = Modes();

	auto modeIndex = 0;
	for (auto i = 0; i != int(modes.size()); ++i) {
		if (modes[i].id == config.mode) {
			modeIndex = i;
		}
	}
	auto toneIndex = 0;
	for (auto i = 0; i != int(tones.size()); ++i) {
		if (tones[i].id == config.tone) {
			toneIndex = i;
		}
	}

	Ui::AddSubsectionTitle(
		layout,
		rpl::single(QString::fromUtf8("Режим в этом чате")));
	const auto modeGroup = std::make_shared<Ui::RadiobuttonGroup>(modeIndex);
	for (auto i = 0; i != int(modes.size()); ++i) {
		layout->add(
			object_ptr<Ui::Radiobutton>(
				layout,
				modeGroup,
				i,
				modes[i].label,
				st::messagePrivacyCheck),
			st::boxRowPadding);
	}

	Ui::AddSkip(layout);
	Ui::AddSubsectionTitle(
		layout,
		rpl::single(QString::fromUtf8("Тон ответа")));
	const auto toneGroup = std::make_shared<Ui::RadiobuttonGroup>(toneIndex);
	for (auto i = 0; i != int(tones.size()); ++i) {
		const auto label = tones[i].emoji.isEmpty()
			? tones[i].name
			: tones[i].emoji + QLatin1Char(' ') + tones[i].name;
		layout->add(
			object_ptr<Ui::Radiobutton>(
				layout,
				toneGroup,
				i,
				label,
				st::messagePrivacyCheck),
			st::boxRowPadding);
	}

	box->addButton(tr::lng_settings_save(), [=] {
		const auto mode = modes[modeGroup->current()].id;
		const auto tone = tones[toneGroup->current()].id;
		Brain::Instance().setChat(
			chatId,
			mode,
			tone,
			crl::guard(box, [=](ChatConfig result) {
				if (!result.ok) {
					controller->showToast(result.error);
					return;
				}
				controller->showToast(QString::fromUtf8(
					"Yukogram: режим и тон этого чата сохранены."));
				box->closeBox();
			}));
	});
	box->addButton(tr::lng_cancel(), [=] {
		box->closeBox();
	});
}

} // namespace

QString BrainChatId(PeerId id) {
	if (peerIsUser(id)) {
		return QString::number(qint64(peerToUser(id).bare));
	} else if (peerIsChat(id)) {
		return QString::number(-qint64(peerToChat(id).bare));
	} else if (peerIsChannel(id)) {
		return QString::number(
			-1000000000000LL - qint64(peerToChannel(id).bare));
	}
	return QString();
}

PeerId PeerFromBrainChatId(const QString &id) {
	auto ok = false;
	const auto value = id.toLongLong(&ok);
	if (!ok || !value) {
		return PeerId();
	} else if (value > 0) {
		return peerFromUser(UserId(BareId(value)));
	} else if (value < -1000000000000LL) {
		return peerFromChannel(ChannelId(BareId(-value - 1000000000000LL)));
	}
	return peerFromChat(ChatId(BareId(-value)));
}

void ShowChatBox(
		not_null<Window::SessionController*> controller,
		PeerId peerId,
		const QString &title) {
	const auto chatId = BrainChatId(peerId);
	if (chatId.isEmpty()) {
		return;
	}
	Brain::Instance().tones(crl::guard(controller, [=](TonesResult tones) {
		if (!tones.ok) {
			controller->showToast(tones.error);
			return;
		}
		Brain::Instance().chat(chatId, crl::guard(controller, [=](ChatConfig config) {
			if (!config.ok) {
				controller->showToast(config.error);
				return;
			}
			controller->show(Box(
				FillChatBox,
				controller,
				chatId,
				title,
				config,
				tones.tones));
		}));
	}));
}

void AddChatAction(
		PeerData *peer,
		not_null<Window::SessionController*> controller,
		const Window::PeerMenuCallback &addAction) {
	if (!peer
		|| !Brain::Instance().settings().enabled
		|| BrainChatId(peer->id).isEmpty()) {
		return;
	}
	const auto id = peer->id;
	const auto title = peer->name();
	addAction(Window::PeerMenuCallback::Args{
		.text = QString::fromUtf8("Yukogram"),
		.handler = nullptr,
		.icon = &st::menuIconFave,
		.fillSubmenu = [=](not_null<Ui::PopupMenu*> menu) {
			menu->addAction(
				QString::fromUtf8("Режим и тон"),
				[=] { ShowChatBox(controller, id, title); },
				&st::menuIconSettings);
			menu->addAction(
				QString::fromUtf8("Кратко о чате"),
				[=] { ShowSummaryBox(controller, id, title); },
				&st::menuIconShowAll);
			if (peerIsUser(id)) {
				menu->addAction(
					QString::fromUtf8("Карточка собеседника"),
					[=] { ShowCardBox(controller, id, title); },
					&st::menuIconProfile);
			}
			menu->addAction(
				QString::fromUtf8("Сохранённые сообщения чата"),
				[=] { ShowArchiveBox(controller, BrainChatId(id)); },
				&st::menuIconRestore);
			menu->addAction(
				QString::fromUtf8("Проверка файлов в чате"),
				[=] { ShowFilesBox(controller, BrainChatId(id)); },
				&st::menuIconReport);
			if (peerIsUser(id) || peerIsChannel(id)) {
				menu->addAction(
					QString::fromUtf8("Доверие к собеседнику"),
					[=] {
						ShowTrustBox(
							controller,
							controller->session().data().peer(id));
					},
					&st::menuIconProfile);
			}
			menu->addAction(
				QString::fromUtf8("Обещания и напоминания"),
				[=] { ShowPromisesBox(controller); },
				&st::menuIconPin);
			menu->addAction(
				QString::fromUtf8("Открыть Yukogram"),
				[=] { ShowBrainWindow(controller); },
				&st::menuIconFave);
		},
	});
}

} // namespace Yukogram
