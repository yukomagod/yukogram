// This is the source code of Yukogram Desktop, a fork of AyuGram Desktop,
// which is a fork of Telegram Desktop.
//
// It is distributed under the GNU GPL v3 with the same terms as the code
// it is based on, see LICENSE and LEGAL in the repository root.
#pragma once

#include "base/basic_types.h"
#include "window/window_peer_menu.h"

class PeerData;
class UserData;

namespace Ui {
class MultiSlideTracker;
class SettingsButton;
class VerticalLayout;
} // namespace Ui

namespace Window {
class SessionController;
} // namespace Window

namespace Yukogram {

// "His messages": the groups the person shares with the user (and public
// groups added by a link) and what he wrote there, found with the usual
// search of Telegram (messages.search from this person). Read only: nothing
// is sent, nothing is marked as read. The messages can be handed to the
// brain as sources of the style.
void ShowHisMessagesBox(
	not_null<Window::SessionController*> controller,
	not_null<UserData*> user);

// A line in the menu of a user's profile and chat.
void AddHisMessagesAction(
	PeerData *peer,
	not_null<Window::SessionController*> controller,
	const Window::PeerMenuCallback &addAction);

// A button in the profile, by the button of the common groups.
[[nodiscard]] not_null<Ui::SettingsButton*> AddHisMessagesButton(
	Ui::VerticalLayout *parent,
	not_null<Window::SessionController*> controller,
	not_null<UserData*> user,
	Ui::MultiSlideTracker &tracker);

} // namespace Yukogram
