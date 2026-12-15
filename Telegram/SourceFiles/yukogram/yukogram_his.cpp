// This is the source code of Yukogram Desktop, a fork of AyuGram Desktop,
// which is a fork of Telegram Desktop.
//
// It is distributed under the GNU GPL v3 with the same terms as the code
// it is based on, see LICENSE and LEGAL in the repository root.
#include "yukogram/yukogram_his.h"

#include "apiwrap.h"
#include "data/data_peer.h"
#include "data/data_session.h"
#include "data/data_user.h"
#include "info/media/info_media_buttons.h"
#include "info/profile/info_profile_values.h"
#include "lang/lang_keys.h"
#include "main/main_session.h"
#include "rpl/event_stream.h"
#include "settings/settings_common.h"
#include "styles/style_layers.h"
#include "styles/style_menu_icons.h"
#include "styles/style_settings.h"
#include "ui/boxes/confirm_box.h"
#include "ui/layers/generic_box.h"
#include "ui/vertical_list.h"
#include "ui/widgets/buttons.h"
#include "ui/widgets/checkbox.h"
#include "ui/widgets/fields/input_field.h"
#include "ui/widgets/labels.h"
#include "ui/wrap/slide_wrap.h"
#include "ui/wrap/vertical_layout.h"
#include "window/window_session_controller.h"
#include "yukogram/yukogram_brain.h"

#include <QtCore/QDateTime>
#include <QtCore/QJsonArray>
#include <QtCore/QJsonDocument>
#include <QtCore/QJsonObject>
#include <QtCore/QRegularExpression>
#include <QtCore/QTimer>

#include <algorithm>
#include <limits>
#include <functional>
#include <memory>
#include <vector>

namespace Yukogram {
namespace {

constexpr auto kPage = 50;
constexpr auto kCommonPage = 100;
constexpr auto kAllCap = 20000; // "All" still has a roof.
constexpr auto kPauseMs = 1000; // Between two requests: spare the account.
constexpr auto kShownCap = 1000;

[[nodiscard]] QString U(const char *text) {
	return QString::fromUtf8(text);
}

struct Item {
	int id = 0;
	int date = 0;
	QString text;
	QString kind;
};

struct Group {
	PeerId peerId = 0;
	QString title;
	int count = -1; // Unknown until the first page.
	std::vector<Item> items;
	int offsetId = 0;
	bool allLoaded = false;
	bool loading = false;
	bool failed = false;
};

struct State {
	State(
		not_null<Window::SessionController*> controller,
		not_null<UserData*> user)
	: controller(controller)
	, user(user) {
	}

	const not_null<Window::SessionController*> controller;
	const not_null<UserData*> user;
	std::vector<Group> groups;
	// How many messages of one group to load by themselves, 0: all.
	int limit = 500;
	bool groupsLoading = false;
	bool running = false;
	rpl::event_stream<> changed;
};

using StatePtr = std::shared_ptr<State>;

[[nodiscard]] Group *FindGroup(State &state, PeerId id) {
	for (auto &group : state.groups) {
		if (group.peerId == id) {
			return &group;
		}
	}
	return nullptr;
}

[[nodiscard]] QString MediaKind(const MTPMessageMedia *media) {
	if (!media) {
		return QString();
	}
	switch (media->type()) {
	case mtpc_messageMediaPhoto: return U("фото");
	case mtpc_messageMediaDocument: return U("файл, видео или голос");
	case mtpc_messageMediaWebPage: return U("ссылка");
	case mtpc_messageMediaPoll: return U("опрос");
	case mtpc_messageMediaGeo:
	case mtpc_messageMediaGeoLive:
	case mtpc_messageMediaVenue: return U("место");
	case mtpc_messageMediaContact: return U("контакт");
	case mtpc_messageMediaDice: return U("кубик");
	default: return U("вложение");
	}
}

// FLOOD_WAIT_N: the server asks to wait N seconds.
[[nodiscard]] int FloodSeconds(const QString &type) {
	const auto prefix = QStringLiteral("FLOOD_WAIT_");
	return type.startsWith(prefix) ? type.mid(prefix.size()).toInt() : 0;
}

[[nodiscard]] QString WaitText(int seconds) {
	if (seconds >= 120) {
		return U("%1 мин").arg((seconds + 59) / 60);
	}
	return U("%1 с").arg(seconds);
}

void ShowFlood(
		not_null<Window::SessionController*> controller,
		int seconds) {
	controller->showToast(
		U("Telegram просит подождать %1. Остановился, чтобы не получить блок.")
			.arg(WaitText(seconds)),
		8000);
}

[[nodiscard]] QString GroupLabel(const Group &group) {
	if (group.failed) {
		return U("недоступно");
	}
	if (group.count < 0) {
		return group.loading ? U("…") : U("не загружено");
	}
	return U("%1 сообщ.").arg(group.count);
}

void AddGroup(State &state, not_null<PeerData*> peer) {
	if (FindGroup(state, peer->id)) {
		return;
	}
	auto group = Group();
	group.peerId = peer->id;
	group.title = peer->name();
	state.groups.push_back(std::move(group));
}

// Common groups: messages.getCommonChats, page by page.
void LoadGroups(StatePtr state, Fn<void()> done) {
	if (state->groupsLoading) {
		return;
	}
	state->groupsLoading = true;
	const auto controller = state->controller;
	const auto next = std::make_shared<std::function<void(PeerId)>>();
	*next = [=](PeerId last) {
		const auto maxId = last
			? (peerIsChat(last)
				? peerToChat(last).bare
				: peerToChannel(last).bare)
			: 0;
		controller->session().api().request(MTPmessages_GetCommonChats(
			state->user->inputUser(),
			MTP_long(maxId),
			MTP_int(kCommonPage)
		)).done(crl::guard(controller, [=](const MTPmessages_Chats &result) {
			const auto &chats = result.match([](const auto &data) {
				return data.vchats().v;
			});
			auto lastId = PeerId(0);
			const auto owner = &controller->session().data();
			for (const auto &chat : chats) {
				if (const auto peer = owner->processChat(chat)) {
					lastId = peer->id;
					if (!peer->migrateTo()) {
						AddGroup(*state, peer);
					}
				}
			}
			if (int(chats.size()) < kCommonPage || !lastId) {
				state->groupsLoading = false;
				*next = nullptr;
				done();
				return;
			}
			(*next)(lastId);
		})).fail(crl::guard(controller, [=](const MTP::Error &error) {
			state->groupsLoading = false;
			*next = nullptr;
			const auto seconds = FloodSeconds(error.type());
			if (seconds) {
				ShowFlood(controller, seconds);
			} else {
				controller->showToast(U("Не получилось получить общие группы."));
			}
			done();
		})).send();
	};
	(*next)(PeerId(0));
}

// One page of the messages of the person in a group: messages.search with
// from_id, an empty query, no filter, 50 at a time by offset_id.
void LoadPage(
		StatePtr state,
		PeerId groupId,
		Fn<void(bool ok, bool flood)> done) {
	const auto group = FindGroup(*state, groupId);
	if (!group || group->loading || group->allLoaded) {
		if (done) {
			done(true, false);
		}
		return;
	}
	const auto controller = state->controller;
	const auto peer = controller->session().data().peerLoaded(groupId);
	if (!peer) {
		group->allLoaded = true;
		group->failed = true;
		if (done) {
			done(false, false);
		}
		return;
	}
	group->loading = true;
	state->changed.fire({});
	controller->session().api().request(MTPmessages_Search(
		MTP_flags(MTPmessages_Search::Flag::f_from_id),
		peer->input(),
		MTP_string(QString()),
		state->user->input(),
		MTPInputPeer(), // saved_peer_id
		MTPVector<MTPReaction>(), // saved_reaction
		MTP_int(0), // top_msg_id
		MTP_inputMessagesFilterEmpty(),
		MTP_int(0), // min_date
		MTP_int(0), // max_date
		MTP_int(group->offsetId),
		MTP_int(0), // add_offset
		MTP_int(kPage),
		MTP_int(0), // max_id
		MTP_int(0), // min_id
		MTP_long(0) // hash
	)).done(crl::guard(controller, [=](const MTPmessages_Messages &result) {
		const auto group = FindGroup(*state, groupId);
		if (!group) {
			return;
		}
		group->loading = false;
		auto count = -1;
		auto received = 0;
		auto lowest = std::numeric_limits<int>::max();
		auto items = std::vector<Item>();
		const auto take = [&](const QVector<MTPMessage> &list) {
			received = int(list.size());
			for (const auto &message : list) {
				message.match([&](const MTPDmessage &data) {
					auto item = Item();
					item.id = data.vid().v;
					item.date = data.vdate().v;
					item.text = QString::fromUtf8(data.vmessage().v);
					item.kind = MediaKind(data.vmedia());
					lowest = std::min(lowest, item.id);
					items.push_back(std::move(item));
				}, [&](const auto &data) {
					lowest = std::min(lowest, data.vid().v);
				});
			}
		};
		result.match([&](const MTPDmessages_messages &data) {
			take(data.vmessages().v);
			count = received;
		}, [&](const MTPDmessages_messagesSlice &data) {
			take(data.vmessages().v);
			count = data.vcount().v;
		}, [&](const MTPDmessages_channelMessages &data) {
			take(data.vmessages().v);
			count = data.vcount().v;
		}, [&](const MTPDmessages_messagesNotModified &) {
		});
		group->count = std::max(count, int(group->items.size() + items.size()));
		for (auto &item : items) {
			group->items.push_back(std::move(item));
		}
		if (received == 0 || lowest == std::numeric_limits<int>::max()) {
			group->allLoaded = true;
		} else {
			group->offsetId = lowest;
			const auto plain = result.match([](const MTPDmessages_messages &) {
				return true;
			}, [](const auto &) {
				return false;
			});
			if (plain && received < kPage) {
				group->allLoaded = true;
			}
			if (group->count >= 0
				&& int(group->items.size()) >= group->count) {
				group->allLoaded = true;
			}
		}
		state->changed.fire({});
		if (done) {
			done(true, false);
		}
	})).fail(crl::guard(controller, [=](const MTP::Error &error) {
		const auto group = FindGroup(*state, groupId);
		if (group) {
			group->loading = false;
		}
		const auto seconds = FloodSeconds(error.type());
		if (seconds) {
			ShowFlood(controller, seconds);
		} else if (group) {
			group->allLoaded = true;
			group->failed = true; // Closed, no rights, left, banned...
		}
		state->changed.fire({});
		if (done) {
			done(false, seconds > 0);
		}
	})).send();
}

[[nodiscard]] bool NeedFirst(const Group &group) {
	return group.items.empty() && !group.allLoaded && !group.loading;
}

[[nodiscard]] bool NeedMore(const State &state, const Group &group) {
	const auto cap = state.limit ? state.limit : kAllCap;
	return !group.allLoaded
		&& !group.loading
		&& int(group.items.size()) < cap;
}

// Goes through the groups one by one with a pause between the requests.
// everything: until every message is loaded, otherwise the first page only.
void LoadAll(StatePtr state, bool everything, Fn<void(bool completed)> done) {
	if (state->running) {
		state->controller->showToast(U("Уже загружаю, подождите."));
		return;
	}
	state->running = true;
	const auto controller = state->controller;
	const auto step = std::make_shared<std::function<void(int)>>();
	const auto finish = [=](bool completed) {
		state->running = false;
		*step = nullptr;
		if (done) {
			done(completed);
		}
	};
	*step = [=](int index) {
		if (index >= int(state->groups.size())) {
			finish(true);
			return;
		}
		const auto &group = state->groups[index];
		const auto need = everything ? NeedMore(*state, group) : NeedFirst(group);
		if (!need) {
			(*step)(index + 1);
			return;
		}
		LoadPage(state, group.peerId, crl::guard(controller, [=](
				bool ok,
				bool flood) {
			if (flood) {
				finish(false);
				return;
			}
			const auto again = ok
				&& everything
				&& (index < int(state->groups.size()))
				&& NeedMore(*state, state->groups[index]);
			QTimer::singleShot(kPauseMs, crl::guard(controller, [=] {
				(*step)(again ? index : index + 1);
			}));
		}));
	};
	(*step)(0);
}

[[nodiscard]] QString FormatDate(int date) {
	return QDateTime::fromSecsSinceEpoch(date).toString(
		QStringLiteral("dd.MM.yyyy HH:mm"));
}

struct Shown {
	const Group *group = nullptr;
	const Item *item = nullptr;
};

void FillMessagesBox(
		not_null<Ui::GenericBox*> box,
		StatePtr state,
		PeerId groupId) {
	const auto controller = state->controller;
	const auto single = (groupId != PeerId(0));
	const auto title = single
		? (FindGroup(*state, groupId)
			? FindGroup(*state, groupId)->title
			: QString())
		: U("Все группы");
	box->setWidth(kBoxWidth);
	box->setTitle(rpl::single(U("Его сообщения")));
	box->setWidth(kBoxWidth);
	box->addRow(object_ptr<Ui::FlatLabel>(
		box,
		rpl::single(title),
		st::boxLabel));
	const auto list = box->addRow(
		object_ptr<Ui::VerticalLayout>(box),
		style::margins());

	const auto refresh = [=] {
		list->clear();
		auto shown = std::vector<Shown>();
		auto loading = false;
		auto known = false;
		for (const auto &group : state->groups) {
			if (single && group.peerId != groupId) {
				continue;
			}
			loading = loading || group.loading;
			known = known || group.count >= 0;
			for (const auto &item : group.items) {
				shown.push_back({ &group, &item });
			}
		}
		if (!single) {
			std::stable_sort(shown.begin(), shown.end(), [](
					const Shown &a,
					const Shown &b) {
				return a.item->date > b.item->date;
			});
		}
		if (shown.size() > kShownCap) {
			shown.resize(kShownCap);
		}
		if (shown.empty()) {
			list->add(
				object_ptr<Ui::FlatLabel>(
					list,
					rpl::single(loading
						? U("Загружаю…")
						: (known
							? U("Здесь его сообщений нет.")
							: U("Пока ничего не загружено."))),
					st::boxLabel),
				st::boxRowPadding);
		}
		for (const auto &entry : shown) {
			const auto peerId = entry.group->peerId;
			const auto messageId = entry.item->id;
			auto head = FormatDate(entry.item->date);
			if (!single) {
				head += U(" · ") + entry.group->title;
			}
			auto body = entry.item->text.trimmed();
			if (!entry.item->kind.isEmpty()) {
				body += (body.isEmpty() ? QString() : QStringLiteral("\n"))
					+ U("[") + entry.item->kind + U("]");
			}
			if (body.isEmpty()) {
				body = U("[пустое сообщение]");
			}
			list->add(
				object_ptr<Ui::FlatLabel>(
					list,
					rpl::single(head + QStringLiteral("\n") + body),
					st::boxLabel),
				st::boxRowPadding);
			const auto open = list->add(
				object_ptr<Ui::LinkButton>(
					list,
					U("Открыть в группе")),
				st::boxRowPadding);
			open->setClickedCallback([=] {
				box->closeBox();
				controller->showPeerHistory(
					peerId,
					Window::SectionShow::Way::Forward,
					MsgId(messageId));
			});
			Ui::AddDivider(list);
		}
	};
	refresh();
	state->changed.events(
	) | rpl::on_next(refresh, box->lifetime());

	const auto more = [=] {
		if (single) {
			LoadPage(state, groupId, nullptr);
		} else {
			LoadAll(state, false, nullptr);
		}
	};
	if (single) {
		box->addLeftButton(
			rpl::single(U("Загрузить ещё")),
			more);
		box->scrolls(
		) | rpl::on_next([=] {
			const auto group = FindGroup(*state, groupId);
			if (group
				&& NeedMore(*state, *group)
				&& box->scrollTop() + box->height() + 120 >= list->height()) {
				more();
			}
		}, box->lifetime());
	}
	box->addButton(tr::lng_close(), [=] { box->closeBox(); });
	if (const auto group = single ? FindGroup(*state, groupId) : nullptr) {
		if (NeedFirst(*group)) {
			more();
		}
	} else if (!single) {
		more();
	}
}

[[nodiscard]] QString UsernameFromLink(QString text) {
	text = text.trimmed();
	for (const auto &prefix : {
		QStringLiteral("https://"),
		QStringLiteral("http://"),
		QStringLiteral("t.me/"),
		QStringLiteral("telegram.me/"),
		QStringLiteral("@"),
	}) {
		if (text.startsWith(prefix, Qt::CaseInsensitive)) {
			text = text.mid(prefix.size());
		}
	}
	for (const auto &prefix : {
		QStringLiteral("t.me/"),
		QStringLiteral("telegram.me/"),
	}) {
		if (text.startsWith(prefix, Qt::CaseInsensitive)) {
			text = text.mid(prefix.size());
		}
	}
	const auto cut = text.indexOf(QRegularExpression(QStringLiteral("[/?#]")));
	if (cut >= 0) {
		text = text.left(cut);
	}
	static const auto valid = QRegularExpression(
		QStringLiteral("^[A-Za-z][A-Za-z0-9_]{3,31}$"));
	return valid.match(text).hasMatch() ? text : QString();
}

void ResolveGroup(StatePtr state, const QString &username) {
	const auto controller = state->controller;
	controller->session().api().request(MTPcontacts_ResolveUsername(
		MTP_flags(0),
		MTP_string(username),
		MTP_string()
	)).done(crl::guard(controller, [=](const MTPcontacts_ResolvedPeer &result) {
		const auto owner = &controller->session().data();
		result.match([&](const MTPDcontacts_resolvedPeer &data) {
			owner->processUsers(data.vusers());
			owner->processChats(data.vchats());
			const auto peer = owner->peerLoaded(peerFromMTP(data.vpeer()));
			if (!peer || !(peer->isMegagroup() || peer->isChat())) {
				controller->showToast(U("Это не группа."));
				return;
			}
			AddGroup(*state, peer);
			state->changed.fire({});
			controller->showToast(U("Добавил: ") + peer->name());
		});
	})).fail(crl::guard(controller, [=](const MTP::Error &error) {
		const auto seconds = FloodSeconds(error.type());
		if (seconds) {
			ShowFlood(controller, seconds);
		} else {
			controller->showToast(U("Не нашёл такую группу."));
		}
	})).send();
}

void FillAddBox(not_null<Ui::GenericBox*> box, StatePtr state) {
	box->setTitle(rpl::single(U("Добавить публичную группу")));
	box->setWidth(kBoxWidth);
	box->addRow(object_ptr<Ui::FlatLabel>(
		box,
		rpl::single(U("Имя или ссылка: @name или t.me/name. Читать его сообщения в публичной группе можно, даже если вы в ней не состоите.")),
		st::boxLabel));
	const auto field = box->addRow(object_ptr<Ui::InputField>(
		box,
		st::defaultInputField,
		rpl::single(U("@имя или t.me/имя")),
		QString()));
	const auto submit = [=] {
		const auto name = UsernameFromLink(field->getLastText());
		if (name.isEmpty()) {
			field->showError();
			return;
		}
		ResolveGroup(state, name);
		box->closeBox();
	};
	box->addButton(rpl::single(U("Добавить")), submit);
	box->addButton(tr::lng_cancel(), [=] { box->closeBox(); });
	box->setFocusCallback([=] { field->setFocusFast(); });
}

// The messages of the person from every group go to the brain as an export
// of a chat (the format of Telegram Desktop): every group becomes a source
// of the style, the owner of the style is not touched.
[[nodiscard]] QByteArray ExportOf(const State &state, const Group &group) {
	auto messages = QJsonArray();
	const auto from = QStringLiteral("user%1").arg(
		peerToUser(state.user->id).bare);
	for (const auto &item : group.items) {
		if (item.text.trimmed().isEmpty()) {
			continue;
		}
		auto message = QJsonObject();
		message.insert(QStringLiteral("id"), item.id);
		message.insert(QStringLiteral("type"), QStringLiteral("message"));
		message.insert(
			QStringLiteral("date_unixtime"),
			QString::number(item.date));
		message.insert(QStringLiteral("from"), state.user->name());
		message.insert(QStringLiteral("from_id"), from);
		message.insert(QStringLiteral("text"), item.text);
		messages.push_back(message);
	}
	auto chat = QJsonObject();
	chat.insert(QStringLiteral("name"), group.title);
	chat.insert(
		QStringLiteral("type"),
		QStringLiteral("private_supergroup"));
	chat.insert(QStringLiteral("id"), qint64(group.peerId.value));
	chat.insert(QStringLiteral("messages"), messages);
	return QJsonDocument(chat).toJson(QJsonDocument::Compact);
}

void SendToBrain(StatePtr state) {
	const auto controller = state->controller;
	controller->showToast(U("Загружаю его сообщения из групп…"));
	LoadAll(state, true, crl::guard(controller, [=](bool completed) {
		if (!completed) {
			return; // The flood wait toast is already shown.
		}
		auto queue = std::make_shared<std::vector<PeerId>>();
		auto total = std::make_shared<int>(0);
		for (const auto &group : state->groups) {
			if (!group.items.empty()) {
				queue->push_back(group.peerId);
			}
		}
		if (queue->empty()) {
			controller->showToast(U("Нечего отправлять."));
			return;
		}
		const auto sent = std::make_shared<int>(0);
		const auto next = std::make_shared<std::function<void()>>();
		*next = [=] {
			if (queue->empty()) {
				*next = nullptr;
				controller->showToast(
					U("В мозг отправлено сообщений: %1, групп: %2.")
						.arg(*total)
						.arg(*sent));
				return;
			}
			const auto id = queue->back();
			queue->pop_back();
			const auto group = FindGroup(*state, id);
			if (!group) {
				(*next)();
				return;
			}
			const auto bytes = std::make_shared<QByteArray>(
				ExportOf(*state, *group));
			const auto count = int(group->items.size());
			Brain::Instance().upload(
				QStringLiteral("/api/style/upload"),
				QStringLiteral("his_%1.json").arg(id.value),
				bytes,
				crl::guard(controller, [=](ApiResult result) {
					if (!result.ok) {
						*next = nullptr;
						controller->showToast(result.error);
						return;
					}
					*total += count;
					++*sent;
					(*next)();
				}));
		};
		(*next)();
	}));
}

[[nodiscard]] QString LimitText(int limit) {
	return limit ? U("%1 на группу").arg(limit) : U("все");
}

void FillLimitBox(
		not_null<Ui::GenericBox*> box,
		StatePtr state,
		Fn<void()> changed) {
	box->setTitle(rpl::single(U("Сколько подгружать")));
	box->setWidth(kBoxWidth);
	box->addRow(object_ptr<Ui::FlatLabel>(
		box,
		rpl::single(U("Сколько его сообщений загружать из каждой группы за раз («Все группы сразу», «Отправить в мозг», прокрутка). «Загрузить ещё» в группе грузит дальше независимо от этого числа. Больше сообщений: дольше и больше запросов к Telegram.")),
		st::boxLabel));
	const auto group = std::make_shared<Ui::RadiobuttonGroup>(state->limit);
	for (const auto value : { 50, 100, 200, 500, 1000, 2000, 5000, 0 }) {
		box->addRow(
			object_ptr<Ui::Radiobutton>(
				box,
				group,
				value,
				value ? U("%1 на группу").arg(value) : U("Все (до %1)").arg(kAllCap),
				st::messagePrivacyCheck),
			st::boxRowPadding);
	}
	box->addButton(rpl::single(U("Готово")), [=] {
		state->limit = group->current();
		changed();
		box->closeBox();
	});
	box->addButton(tr::lng_cancel(), [=] { box->closeBox(); });
}

void FillMainBox(not_null<Ui::GenericBox*> box, StatePtr state) {
	const auto controller = state->controller;
	box->setWidth(kBoxWidth);
	box->setTitle(rpl::single(U("Его сообщения")));
	box->setWidth(kBoxWidth);
	box->addRow(object_ptr<Ui::FlatLabel>(
		box,
		rpl::single(state->user->name()),
		st::boxLabel));
	box->addRow(object_ptr<Ui::FlatLabel>(
		box,
		rpl::single(U("Показаны группы, где вы с ним оба состоите. Группы, где он есть, а вас нет, Telegram не показывает: так он устроен. Публичную группу можно добавить по ссылке. Только чтение: ничего не отправляется и не отмечается прочитанным.")),
		st::boxLabel));
	const auto list = box->addRow(
		object_ptr<Ui::VerticalLayout>(box),
		style::margins());

	const auto addAction = [=](const QString &text, const QString &value, Fn<void()> callback) {
		Settings::AddButtonWithLabel(
			list,
			rpl::single(text),
			rpl::single(value),
			st::settingsButtonNoIcon
		)->setClickedCallback(std::move(callback));
	};
	const auto refresh = [=] {
		list->clear();
		Ui::AddSkip(list);
		Ui::AddSubsectionTitle(list, rpl::single(U("Группы")));
		if (state->groupsLoading) {
			list->add(
				object_ptr<Ui::FlatLabel>(
					list,
					rpl::single(U("Загружаю список групп…")),
					st::boxLabel),
				st::boxRowPadding);
		} else if (state->groups.empty()) {
			list->add(
				object_ptr<Ui::FlatLabel>(
					list,
					rpl::single(U("Общих групп нет.")),
					st::boxLabel),
				st::boxRowPadding);
		}
		for (const auto &group : state->groups) {
			const auto id = group.peerId;
			addAction(group.title, GroupLabel(group), [=] {
				controller->show(Box(FillMessagesBox, state, id));
			});
		}
		Ui::AddSkip(list);
		Ui::AddSubsectionTitle(list, rpl::single(U("Действия")));
		addAction(U("Все группы сразу"), QString(), [=] {
			LoadAll(state, false, crl::guard(controller, [=](bool completed) {
				if (completed) {
					controller->show(Box(FillMessagesBox, state, PeerId(0)));
				}
			}));
		});
		addAction(U("Сколько подгружать"), LimitText(state->limit), [=] {
			controller->show(Box(FillLimitBox, state, [=] {
				state->changed.fire({});
			}));
		});
		addAction(U("Добавить публичную группу"), QString(), [=] {
			controller->show(Box(FillAddBox, state));
		});
		addAction(U("Отправить в мозг"), QString(), [=] {
			controller->show(Ui::MakeConfirmBox({
				.text = U("Загрузить все его сообщения из этих групп и отправить в мозг? Каждая группа станет источником в «Источниках стиля». Ваш стиль и владелец не меняются. Загрузка идёт медленно, с паузой между запросами."),
				.confirmed = [=](Fn<void()> &&close) {
					close();
					SendToBrain(state);
				},
				.confirmText = U("Отправить"),
			}));
		});
	};
	refresh();
	state->changed.events(
	) | rpl::on_next(refresh, box->lifetime());

	LoadGroups(state, crl::guard(controller, [=] {
		state->changed.fire({});
	}));
	state->changed.fire({});

	box->addButton(tr::lng_close(), [=] { box->closeBox(); });
}

} // namespace

void ShowHisMessagesBox(
		not_null<Window::SessionController*> controller,
		not_null<UserData*> user) {
	const auto state = std::make_shared<State>(controller, user);
	controller->show(Box(FillMainBox, state));
}

void AddHisMessagesAction(
		PeerData *peer,
		not_null<Window::SessionController*> controller,
		const Window::PeerMenuCallback &addAction) {
	const auto user = peer ? peer->asUser() : nullptr;
	if (!user || user->isSelf() || user->isBot() || user->isInaccessible()) {
		return;
	}
	addAction(Window::PeerMenuCallback::Args{
		.text = U("Его сообщения в группах"),
		.handler = [=] { ShowHisMessagesBox(controller, user); },
		.icon = &st::menuIconShowAll,
	});
}

not_null<Ui::SettingsButton*> AddHisMessagesButton(
		Ui::VerticalLayout *parent,
		not_null<Window::SessionController*> controller,
		not_null<UserData*> user,
		Ui::MultiSlideTracker &tracker) {
	auto result = Info::Media::AddCountedButton(
		parent,
		Info::Profile::CommonGroupsCountValue(user),
		[](int) { return QString::fromUtf8("Его сообщения"); },
		tracker)->entity();
	result->addClickHandler([=] {
		ShowHisMessagesBox(controller, user);
	});
	return result;
}

} // namespace Yukogram
