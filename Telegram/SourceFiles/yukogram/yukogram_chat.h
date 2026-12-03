// This is the source code of Yukogram Desktop, a fork of AyuGram Desktop,
// which is a fork of Telegram Desktop.
//
// It is distributed under the GNU GPL v3 with the same terms as the code
// it is based on, see LICENSE and LEGAL in the repository root.
#pragma once

#include "base/basic_types.h"
#include "data/data_peer_id.h"
#include "window/window_peer_menu.h"

#include <QtCore/QString>

class PeerData;

namespace Window {
class SessionController;
} // namespace Window

namespace Yukogram {

// The chat id the way Telegram's API (and so the brain) writes it: a user
// is its id, a group is minus its id, a channel and a supergroup are
// -1000000000000 minus its id. Empty for anything else.
[[nodiscard]] QString BrainChatId(PeerId id);

// The way back: the peer of a chat id of the brain, empty when it is not one.
[[nodiscard]] PeerId PeerFromBrainChatId(const QString &id);

// A box with how Yukogram works in the chat (mode and tone of the answer).
// Asks the brain first and tells why when it is not there.
void ShowChatBox(
	not_null<Window::SessionController*> controller,
	PeerId peerId,
	const QString &title);

// "Yukogram: mode and tone" in the menu of a chat.
void AddChatAction(
	PeerData *peer,
	not_null<Window::SessionController*> controller,
	const Window::PeerMenuCallback &addAction);

} // namespace Yukogram
