# Lemma backend route inventory

Generated from the committed OpenAPI specification. Do not edit by hand;
run `uv run python scripts/generate_route_inventory.py`.

## agent

| Method | Path | Operation ID | Summary |
| --- | --- | --- | --- |
| DELETE | `/me/runtime/agent-hosts/{host_id}` | `agent.host.revoke` | Revoke Agent Host |
| DELETE | `/organizations/{organization_id}/agent-runtime/default` | `agent.runtime.default.clear` | Clear the Organization's Default Model |
| DELETE | `/organizations/{organization_id}/agent-runtime/profiles/{profile_id}` | `agent.runtime.profiles.archive` | Archive Agent Runtime Profile |
| DELETE | `/pods/{pod_id}/agents/{agent_name}` | `agent.delete` | Delete Agent |
| DELETE | `/pods/{pod_id}/conversations/{conversation_id}/messages/{message_id}` | `agent.conversation.message.withdraw` | Withdraw Queued Conversation Message |
| DELETE | `/pods/{pod_id}/pod-links/{asking_pod_id}` | `agent.pod_link.disconnect` | Disconnect A Pod From This One |
| GET | `/me/runtime/agent-hosts` | `agent.host.list` | List Agent Hosts |
| GET | `/me/runtime/agent-hosts/{host_id}/harnesses` | `agent.host.harnesses.list` | List Agent Host Harnesses |
| GET | `/organizations/{organization_id}/agent-runtime/profiles` | `agent.runtime.profiles.list` | List Available Agent Runtime Profiles |
| GET | `/organizations/{organization_id}/agent-runtime/profiles/{profile_id}` | `agent.runtime.profiles.get` | Get Agent Runtime Profile |
| GET | `/pods/{pod_id}/agents` | `agent.list` | List Agents |
| GET | `/pods/{pod_id}/agents/{agent_name}` | `agent.get` | Get Agent |
| GET | `/pods/{pod_id}/agents/{agent_name}/permissions` | `agent.permissions.get` | Get Agent Resource Permissions |
| GET | `/pods/{pod_id}/askable-pods` | `agent.askable_pod.list` | List Pods This Pod Can Ask |
| GET | `/pods/{pod_id}/conversations` | `agent.conversation.list` | List Pod Agent Conversations |
| GET | `/pods/{pod_id}/conversations/pending-interactions` | `agent.conversation.pending_interaction.list` | List Interactions Waiting On You |
| GET | `/pods/{pod_id}/conversations/repositories` | `agent.conversation.repository.list` | List Repositories A Conversation Can Open In |
| GET | `/pods/{pod_id}/conversations/{conversation_id}` | `agent.conversation.get` | Get Pod Conversation |
| GET | `/pods/{pod_id}/conversations/{conversation_id}/approvals` | `agent.conversation.approval.list` | List Agent Run Approvals |
| GET | `/pods/{pod_id}/conversations/{conversation_id}/changes` | `agent.conversation.changes.get` | Get Conversation Changes |
| GET | `/pods/{pod_id}/conversations/{conversation_id}/messages` | `agent.conversation.message.list` | List Pod Conversation Messages |
| GET | `/pods/{pod_id}/conversations/{conversation_id}/runs/{run_id}` | `agent.conversation.run.get` | Get Conversation Run |
| GET | `/pods/{pod_id}/conversations/{conversation_id}/stream` | `agent.conversation.stream` | Stream Pod Conversation |
| GET | `/pods/{pod_id}/conversations/{conversation_id}/usage` | `agent.conversation.usage.get` | Get Conversation Usage |
| GET | `/pods/{pod_id}/pod-links` | `agent.pod_link.list` | List Pods That Can Ask This Pod |
| PATCH | `/organizations/{organization_id}/agent-runtime/profiles/{profile_id}` | `agent.runtime.profiles.update` | Update Agent Runtime Profile |
| PATCH | `/pods/{pod_id}/agents/{agent_name}` | `agent.update` | Update Agent |
| PATCH | `/pods/{pod_id}/conversations/{conversation_id}` | `agent.conversation.update` | Update Pod Conversation |
| POST | `/me/runtime/agent-host-pairings` | `agent.host.pairing.create` | Create Agent Host Pairing |
| POST | `/organizations/{organization_id}/agent-runtime/profiles` | `agent.runtime.profiles.create` | Create Agent Runtime Profile |
| POST | `/organizations/{organization_id}/agent-runtime/profiles/{profile_id}/restore` | `agent.runtime.profiles.restore` | Restore Agent Runtime Profile |
| POST | `/organizations/{organization_id}/agent-runtime/profiles/{profile_id}/test` | `agent.runtime.profiles.test` | Test a Saved Model Provider |
| POST | `/pods/{pod_id}/agents` | `agent.create` | Create Agent |
| POST | `/pods/{pod_id}/conversations` | `agent.conversation.create` | Create Pod Agent Conversation |
| POST | `/pods/{pod_id}/conversations/{conversation_id}/approvals/{approval_id}/decision` | `agent.conversation.approval.resolve` | Resolve User Approval |
| POST | `/pods/{pod_id}/conversations/{conversation_id}/messages` | `agent.conversation.message.send` | Send Pod Conversation Message |
| POST | `/pods/{pod_id}/conversations/{conversation_id}/messages/append` | `agent.conversation.message.append` | Append Pod Conversation Message |
| POST | `/pods/{pod_id}/conversations/{conversation_id}/messages/{message_id}/report` | `agent.conversation.message.report` | Report Conversation Message |
| POST | `/pods/{pod_id}/conversations/{conversation_id}/retry` | `agent.conversation.retry` | Retry Failed Pod Conversation Run |
| POST | `/pods/{pod_id}/conversations/{conversation_id}/stop` | `agent.conversation.stop` | Stop Pod Conversation |
| POST | `/pods/{pod_id}/widgets/{conversation_id}/{tool_call_id}/embed-token` | `widget.embed_token` | Mint Widget Embed URL |
| POST | `/tools/report-feedback` | `agent.tool.report_feedback` | Agent Report Feedback |
| POST | `/tools/web-search` | `agent.tool.web_search` | Agent Web Search |
| PUT | `/organizations/{organization_id}/agent-runtime/default` | `agent.runtime.default.set` | Set the Organization's Default Model |
| PUT | `/pods/{pod_id}/agents/{agent_name}/permissions` | `agent.permissions.replace` | Replace Agent Resource Permissions |
| PUT | `/pods/{pod_id}/pod-links/{asking_pod_id}` | `agent.pod_link.connect` | Connect A Pod To This One |

## agent_surfaces

| Method | Path | Operation ID | Summary |
| --- | --- | --- | --- |
| DELETE | `/pods/{pod_id}/surface-setup/slack/app-creation/{team_id}` | `agent.surface.slack_app_creation.forget` | Forget Slack Configuration Token |
| DELETE | `/pods/{pod_id}/surfaces/{surface_name}` | `agent.surface.delete` | Delete Surface |
| DELETE | `/pods/{pod_id}/web-widgets/{widget_id}` | `agent.web_widget.delete` | Delete Widget |
| DELETE | `/surfaces/me/telegram-accounts/{account_id}` | `agent.surface.unlink_my_telegram_account` | Unlink My Telegram Account |
| GET | `/pods/{pod_id}/available-surfaces` | `agent.surface.available` | List Available Surfaces |
| GET | `/pods/{pod_id}/channels/{channel_id}/sources/{source_id}` | `channel.source.get` | Get Source |
| GET | `/pods/{pod_id}/members/{member}/notices/{message_id}` | `agent.notice.get` | Get Notice |
| GET | `/pods/{pod_id}/surface-setup/slack/app-creation` | `agent.surface.slack_app_creation.list` | List Slack App Workspaces |
| GET | `/pods/{pod_id}/surface-setup/slack/manager` | `agent.surface.slack_manager.list` | List Slack Managed Workspaces |
| GET | `/pods/{pod_id}/surface-setup/{platform}` | `agent.surface.setup_guide` | Get Surface Setup Guide |
| GET | `/pods/{pod_id}/surfaces` | `agent.surface.list` | List Surfaces |
| GET | `/pods/{pod_id}/surfaces/{surface_name}` | `agent.surface.get` | Get Surface |
| GET | `/pods/{pod_id}/surfaces/{surface_name}/channels` | `agent.surface.channels` | List Surface Channels |
| GET | `/pods/{pod_id}/surfaces/{surface_name}/setup` | `agent.surface.setup` | Get Surface Setup |
| GET | `/pods/{pod_id}/telegram-bot-setups/{setup_id}` | `agent.surface.telegram_managed.get` | Get Telegram Managed Bot Setup |
| GET | `/pods/{pod_id}/telegram-identity-links/{code}` | `telegram_identity_link.get` | Get Identity Link |
| GET | `/pods/{pod_id}/web-widgets` | `agent.web_widget.list` | List Widgets |
| GET | `/public/web/{public_key}/challenge` | `public.web.challenge.read` | Web Challenge |
| GET | `/public/web/{public_key}/history` | `public.web.history.read` | Web Read History |
| GET | `/public/web/{public_key}/rows` | `public.web.rows.read` | Web Read Rows |
| GET | `/public/web/{public_key}/stream` | `public.web.stream.read` | Web Stream Answers |
| GET | `/public/web/{public_key}/table` | `public.web.table.read` | Web Read Table |
| GET | `/surface-setup/slack/install` | `agent.surface.slack_install.availability` | Slack Install Availability |
| GET | `/surface-setup/slack/manifest` | `agent.surface.slack_manifest` | Get Slack App Manifest |
| GET | `/surfaces/me` | `agent.surface.list_mine` | List My Surfaces |
| GET | `/surfaces/me/telegram-accounts` | `agent.surface.list_my_telegram_accounts` | List My Telegram Accounts |
| GET | `/surfaces/teams/admin-consent/callback` | `agent.surface.teams_admin_consent_callback` | Teams Admin Consent Callback |
| GET | `/surfaces/webhooks/whatsapp/numbers/{phone_number_id}` | `surface.webhook.verify_whatsapp_number` | Verify a pooled WhatsApp number's own callback URL |
| GET | `/surfaces/webhooks/{platform}` | `surface.webhook.verify` | Verify surface webhook using the platform callback URL |
| GET | `/surfaces/{surface_id}/webhook` | `surface.webhook.verify_surface` | Verify surface webhook using a surface-level callback URL |
| PATCH | `/pods/{pod_id}/channels/{channel_id}/sources/{source_id}` | `channel.source.update` | Update Source |
| PATCH | `/pods/{pod_id}/surfaces/{surface_name}` | `agent.surface.update` | Update Surface |
| PATCH | `/pods/{pod_id}/web-widgets/{widget_id}` | `agent.web_widget.update` | Update Widget |
| POST | `/pods/{pod_id}/channels/telegram-links` | `channel.telegram_link.create` | Telegram Link |
| POST | `/pods/{pod_id}/channels/whatsapp-groups` | `channel.whatsapp_group.start` | Start Whatsapp Group |
| POST | `/pods/{pod_id}/contacts/{contact_id}/outreach` | `contact.outreach.send` | Send Outreach |
| POST | `/pods/{pod_id}/members/me/notices` | `agent.notice.send_self` | Send Self Notice |
| POST | `/pods/{pod_id}/members/{member}/notices` | `agent.notice.send` | Send Notice |
| POST | `/pods/{pod_id}/surface-setup/slack/apps` | `agent.surface.slack_app.create` | Create Slack App |
| POST | `/pods/{pod_id}/surfaces` | `agent.surface.create` | Create Surface |
| POST | `/pods/{pod_id}/surfaces/{surface_name}/send` | `agent.surface.send` | Send Surface Message |
| POST | `/pods/{pod_id}/telegram-bot-setups` | `agent.surface.telegram_managed.start` | Start Telegram Managed Bot Setup |
| POST | `/pods/{pod_id}/telegram-identity-links` | `telegram_identity_link.create` | Create Identity Link |
| POST | `/pods/{pod_id}/telegram-identity-links/{code}/confirm` | `telegram_identity_link.confirm` | Confirm Identity Link |
| POST | `/pods/{pod_id}/telegram-identity-links/{code}/decline` | `telegram_identity_link.decline` | Decline Identity Link |
| POST | `/pods/{pod_id}/web-widgets` | `agent.web_widget.create` | Create Widget |
| POST | `/pods/{pod_id}/web-widgets/{widget_id}/secret` | `agent.web_widget.reissue` | Reissue Widget |
| POST | `/public/web/{public_key}/code` | `public.web.code.send` | Web Send Code |
| POST | `/public/web/{public_key}/code/verify` | `public.web.code.verify` | Web Verify Code |
| POST | `/public/web/{public_key}/messages` | `public.web.message.send` | Web Send Message |
| POST | `/public/web/{public_key}/rows` | `public.web.row.add` | Web Add Row |
| POST | `/public/web/{public_key}/session` | `public.web.session.start` | Web Start Session |
| POST | `/surface-setup/slack/install` | `agent.surface.slack_install.start` | Start Slack Install Flow |
| POST | `/surface-setup/slack/people/sign-in` | `agent.surface.slack_person.sign_in` | Start Slack Sign In |
| POST | `/surfaces/webhooks/telegram-manager` | `surface.webhook.handle_telegram_manager` | Handle Telegram manager-bot webhook |
| POST | `/surfaces/webhooks/whatsapp/numbers/{phone_number_id}` | `surface.webhook.handle_whatsapp_number` | Handle a webhook delivered to one pooled WhatsApp number |
| POST | `/surfaces/webhooks/{platform}` | `surface.webhook.handle_platform` | Handle platform-level surface webhook |
| POST | `/surfaces/{surface_id}/webhook` | `surface.webhook.handle_surface` | Handle surface-level webhook |
| PUT | `/pods/{pod_id}/surface-setup/slack/app-creation` | `agent.surface.slack_app_creation.save` | Save Slack Configuration Token |
| PUT | `/pods/{pod_id}/surface-setup/slack/manager` | `agent.surface.slack_manager.bind` | Bind Slack Manager |
| PUT | `/surfaces/me/default` | `agent.surface.set_my_default` | Set My Default Surface |

## apps

| Method | Path | Operation ID | Summary |
| --- | --- | --- | --- |
| DELETE | `/pods/{pod_id}/apps/{app_name}` | `app.delete` | Delete App |
| GET | `/pods/{pod_id}/apps` | `app.list` | List Apps |
| GET | `/pods/{pod_id}/apps/{app_name}` | `app.get` | Get App |
| GET | `/pods/{pod_id}/apps/{app_name}/assets` | `app.asset.root.get` | Get App Root Asset |
| GET | `/pods/{pod_id}/apps/{app_name}/assets/{asset_path}` | `app.asset.get` | Get App Asset |
| GET | `/pods/{pod_id}/apps/{app_name}/dist/archive` | `app.dist.archive.get` | Download App Dist Archive |
| GET | `/pods/{pod_id}/apps/{app_name}/releases` | `app.release.list` | List App Releases |
| GET | `/pods/{pod_id}/apps/{app_name}/source/archive` | `app.source.archive.get` | Download App Source Archive |
| PATCH | `/pods/{pod_id}/apps/{app_name}` | `app.update` | Update App |
| POST | `/pods/{pod_id}/apps` | `app.create` | Create App |
| POST | `/pods/{pod_id}/apps/from-widget` | `app.create_from_widget` | Save Widget As App |
| POST | `/pods/{pod_id}/apps/{app_name}/bundle` | `app.bundle.upload` | Upload App Bundle |
| POST | `/pods/{pod_id}/apps/{app_name}/releases/{release_ref}/promote` | `app.release.promote` | Promote App Release |

## calls

| Method | Path | Operation ID | Summary |
| --- | --- | --- | --- |
| GET | `/pods/{pod_id}/calls/config` | `call.config` | Call configuration |
| POST | `/pods/{pod_id}/calls` | `call.open` | Open a call |

## channels

| Method | Path | Operation ID | Summary |
| --- | --- | --- | --- |
| DELETE | `/pods/{pod_id}/blocks/{kind}:{person_id}` | `channel.block.remove` | Unblock Person |
| DELETE | `/pods/{pod_id}/channels/{channel_id}` | `channel.delete` | Delete Channel |
| DELETE | `/pods/{pod_id}/channels/{channel_id}/members/me` | `channel.member.leave` | Leave Channel |
| DELETE | `/pods/{pod_id}/channels/{channel_id}/members/{kind}:{member_id}` | `channel.member.remove` | Remove Member |
| DELETE | `/pods/{pod_id}/channels/{channel_id}/messages/{message_id}` | `channel.message.delete` | Delete Message |
| DELETE | `/pods/{pod_id}/channels/{channel_id}/table-grants/{table_name}` | `channel.table_grant.remove` | Remove Table Grant |
| GET | `/pods/{pod_id}/blocks` | `channel.block.list` | List Blocks |
| GET | `/pods/{pod_id}/channels` | `channel.list` | List Channels |
| GET | `/pods/{pod_id}/channels/{channel_id}` | `channel.get` | Get Channel |
| GET | `/pods/{pod_id}/channels/{channel_id}/messages` | `channel.message.list` | List Messages |
| GET | `/pods/{pod_id}/channels/{channel_id}/messages/{message_id}/deliveries` | `channel.delivery.list` | List Deliveries |
| GET | `/pods/{pod_id}/channels/{channel_id}/messages/{message_id}/files/{file_id}` | `channel.message.file` | Line File |
| GET | `/pods/{pod_id}/channels/{channel_id}/messages/{message_id}/thread` | `channel.message.thread` | List Thread |
| GET | `/pods/{pod_id}/channels/{channel_id}/table-grants` | `channel.table_grant.list` | List Table Grants |
| GET | `/pods/{pod_id}/inbox` | `channel.inbox.get` | Get Inbox |
| GET | `/pods/{pod_id}/search` | `channel.search` | Search |
| PATCH | `/pods/{pod_id}/channels/{channel_id}` | `channel.update` | Update Channel |
| PATCH | `/pods/{pod_id}/channels/{channel_id}/members/me` | `channel.member.me_update` | Update My Membership |
| PATCH | `/pods/{pod_id}/channels/{channel_id}/members/{kind}:{member_id}` | `channel.member.update` | Update Member |
| PATCH | `/pods/{pod_id}/channels/{channel_id}/messages/{message_id}` | `channel.message.update` | Edit Message |
| POST | `/pods/{pod_id}/channels` | `channel.create` | Create Channel |
| POST | `/pods/{pod_id}/channels/me` | `channel.me.create` | Create My Channel |
| POST | `/pods/{pod_id}/channels/{channel_id}/members` | `channel.member.add` | Add Members |
| POST | `/pods/{pod_id}/channels/{channel_id}/members/me` | `channel.member.join` | Join Channel |
| POST | `/pods/{pod_id}/channels/{channel_id}/messages` | `channel.message.post` | Post Message |
| POST | `/pods/{pod_id}/channels/{channel_id}/messages/{message_id}/answer` | `channel.message.answer` | Answer Question |
| POST | `/pods/{pod_id}/channels/{channel_id}/messages/{message_id}/deliveries/{delivery_id}/retry` | `channel.delivery.retry` | Retry Delivery |
| POST | `/pods/{pod_id}/channels/{channel_id}/messages/{message_id}/report` | `channel.message.report` | Report Line |
| POST | `/pods/{pod_id}/channels/{channel_id}/messages/{message_id}/share` | `channel.message.share` | Share Message |
| POST | `/pods/{pod_id}/channels/{channel_id}/read` | `channel.read` | Mark Read |
| PUT | `/pods/{pod_id}/blocks/{kind}:{person_id}` | `channel.block.add` | Block Person |
| PUT | `/pods/{pod_id}/channels/{channel_id}/table-grants/{table_name}` | `channel.table_grant.set` | Set Table Grant |

## connectors

| Method | Path | Operation ID | Summary |
| --- | --- | --- | --- |
| DELETE | `/organizations/{organization_id}/connectors/accounts/{account_id}` | `connector.account.delete` | Delete Account |
| DELETE | `/organizations/{organization_id}/connectors/auth-configs/{auth_config_name}` | `connector.auth_config.delete` | Delete Auth Config |
| DELETE | `/organizations/{organization_id}/connectors/github/installations/{installation_id}` | `connector.github_installation.release` | Stop Using A GitHub Installation |
| DELETE | `/organizations/{organization_id}/connectors/github/installations/{installation_id}/holders/{holder_organization_id}` | `connector.github_installation.revoke_holder` | End An Organization's Use Of A GitHub Installation |
| DELETE | `/pods/{pod_id}/connector-accounts/{pod_account_id}` | `pod.connector_account.remove` | Remove An Account From The Pod |
| DELETE | `/pods/{pod_id}/connectors/{slug}` | `pod.connector.delete` | Remove Pod Connector |
| GET | `/connectors` | `connector.list` | List Connectors |
| GET | `/connectors/connect-requests/oauth/callback` | `connector.oauth.callback` | OAuth Callback |
| GET | `/connectors/{connector_id}` | `connector.get` | Get Connector |
| GET | `/connectors/{connector_id}/skill` | `connector.skill.get` | Get Connector Skill |
| GET | `/me/connectors/accounts/{account_id}/pods` | `connector.account.pods` | Where One Of My Accounts Is Used |
| GET | `/organizations/{organization_id}/connector-operations` | `connector.operation.search` | Search Connector Operations Across Installs |
| GET | `/organizations/{organization_id}/connectors/accounts` | `connector.account.list` | List Accounts |
| GET | `/organizations/{organization_id}/connectors/accounts/{account_id}` | `connector.account.get` | Get Account |
| GET | `/organizations/{organization_id}/connectors/accounts/{account_id}/github/installations` | `connector.account.installations` | Account Installations |
| GET | `/organizations/{organization_id}/connectors/auth-configs` | `connector.auth_config.list` | List Auth Configs |
| GET | `/organizations/{organization_id}/connectors/auth-configs/{auth_config_name}` | `connector.auth_config.get` | Get Auth Config |
| GET | `/organizations/{organization_id}/connectors/github/installations/{installation_id}/holders` | `connector.github_installation.holders` | Organizations Using A GitHub Installation |
| GET | `/organizations/{organization_id}/connectors/status` | `connector.status.get` | Get Connector Status |
| GET | `/organizations/{organization_id}/connectors/{auth_config_name}/operations` | `connector.operation.discover` | Discover Connector Operations |
| GET | `/organizations/{organization_id}/connectors/{auth_config_name}/operations/{operation_name}` | `connector.operation.detail` | Get Connector Operation Details |
| GET | `/organizations/{organization_id}/connectors/{auth_config_name}/triggers` | `connector.trigger.list` | List Connector Triggers |
| GET | `/organizations/{organization_id}/connectors/{auth_config_name}/triggers/{trigger_name}` | `connector.trigger.get` | Get Connector Trigger |
| GET | `/organizations/{organization_id}/installations/{auth_config_id}/impact` | `connector.installation.impact` | What Removing An Installation Would Stop |
| GET | `/pods/{pod_id}/connections` | `pod.connection.list` | My Connections Here |
| GET | `/pods/{pod_id}/connector-accounts` | `pod.connector_account.list` | List Accounts In Use In The Pod |
| GET | `/pods/{pod_id}/connectors` | `pod.connector.list` | List Pod Connectors |
| GET | `/pods/{pod_id}/connectors/{slug}` | `pod.connector.get` | Get Pod Connector |
| GET | `/pods/{pod_id}/connectors/{slug}/coverage` | `pod.connector.coverage` | Who A Per-Member Connector Is Waiting On |
| GET | `/pods/{pod_id}/connectors/{slug}/operations` | `pod.connector.operation.list` | Discover Pod Connector Operations |
| GET | `/pods/{pod_id}/connectors/{slug}/operations/{operation_name}` | `pod.connector.operation.get` | Get Pod Connector Operation |
| PATCH | `/organizations/{organization_id}/connectors/accounts/{account_id}` | `connector.account.update` | Update Account |
| PATCH | `/organizations/{organization_id}/connectors/auth-configs/{auth_config_name}` | `connector.auth_config.update` | Update Auth Config |
| PATCH | `/pods/{pod_id}/connector-accounts/{pod_account_id}` | `pod.connector_account.update` | Share Or Withdraw Your Account In The Pod |
| PATCH | `/pods/{pod_id}/connectors/{slug}` | `pod.connector.update` | Update Pod Connector |
| POST | `/organizations/{organization_id}/connectors/accounts` | `connector.account.create` | Create Account |
| POST | `/organizations/{organization_id}/connectors/accounts/{account_id}/github/installations` | `connector.account.bind_installation` | Bind Account Installation |
| POST | `/organizations/{organization_id}/connectors/auth-configs` | `connector.auth_config.create` | Create Auth Config |
| POST | `/organizations/{organization_id}/connectors/auth-configs/{auth_config_name}/operations/refresh` | `connector.auth_config.refresh_operations` | Refresh Auth Config Operations |
| POST | `/organizations/{organization_id}/connectors/connect-requests` | `connector.connect_request.create` | Initiate Connect Request |
| POST | `/organizations/{organization_id}/connectors/connect-requests/install` | `connector.connect_request.install` | Start Install Step |
| POST | `/organizations/{organization_id}/connectors/{auth_config_name}/operations/details` | `connector.operation.details.batch` | Get Connector Operation Details In Batch |
| POST | `/organizations/{organization_id}/connectors/{auth_config_name}/operations/{operation_name}/execute` | `connector.operation.execute` | Execute Connector Operation (deprecated) |
| POST | `/pods/{pod_id}/connector-accounts` | `pod.connector_account.add` | Add One Of Your Accounts To The Pod |
| POST | `/pods/{pod_id}/connector-accounts/{pod_account_id}/share-as` | `pod.connector_account.share_as` | Share Your Account As A Pod Connector |
| POST | `/pods/{pod_id}/connectors` | `pod.connector.create` | Declare A Pod Connector |
| POST | `/pods/{pod_id}/connectors/{slug}/ask-members` | `pod.connector.ask_members` | Ask Members To Connect |
| POST | `/pods/{pod_id}/connectors/{slug}/git-credential` | `pod.connector.git_credential.create` | Get An App Git Token For One Repository |
| POST | `/pods/{pod_id}/connectors/{slug}/operations/{operation_name}/execute` | `pod.connector.operation.execute` | Execute Pod Connector Operation |

## contacts

| Method | Path | Operation ID | Summary |
| --- | --- | --- | --- |
| DELETE | `/pods/{pod_id}/contacts/{contact_id}` | `contact.delete` | Delete Contact |
| GET | `/pods/{pod_id}/contacts` | `contact.list` | List Contacts |
| GET | `/pods/{pod_id}/contacts/{contact_id}` | `contact.get` | Get Contact |
| GET | `/pods/{pod_id}/contacts/{contact_id}/export` | `contact.export` | Export Contact |
| PATCH | `/pods/{pod_id}/contacts/{contact_id}` | `contact.update` | Update Contact |

## datastore

| Method | Path | Operation ID | Summary |
| --- | --- | --- | --- |
| DELETE | `/pods/{pod_id}/datastore/files/by-path` | `file.delete` | Delete File Or Folder |
| DELETE | `/pods/{pod_id}/datastore/files/by-path/markdown` | `file.markdown.detach` | Detach Document Markdown |
| DELETE | `/pods/{pod_id}/datastore/files/signed-urls/{code}` | `file.signed_url.revoke` | Revoke a public signed URL |
| DELETE | `/pods/{pod_id}/datastore/hooks/{name}` | `hook.delete` | Delete A Hook |
| DELETE | `/pods/{pod_id}/datastore/tables/{table_name}` | `table.delete` | Delete Table |
| DELETE | `/pods/{pod_id}/datastore/tables/{table_name}/columns/{column_name}` | `table.column.remove` | Remove Column |
| DELETE | `/pods/{pod_id}/datastore/tables/{table_name}/public-rows` | `table.public_rows.close` | Stop People Outside Adding Rows |
| DELETE | `/pods/{pod_id}/datastore/tables/{table_name}/records/{record_id}` | `record.delete` | Delete Record |
| GET | `/pods/{pod_id}/datastore/files` | `file.list` | List Files |
| GET | `/pods/{pod_id}/datastore/files/by-path` | `file.get` | Get File |
| GET | `/pods/{pod_id}/datastore/files/children` | `file.children.list` | List a document's derived child files |
| GET | `/pods/{pod_id}/datastore/files/children/content` | `file.child.get` | Fetch a document's child artifact by path |
| GET | `/pods/{pod_id}/datastore/files/download` | `file.download` | Download File |
| GET | `/pods/{pod_id}/datastore/files/signed-urls` | `file.signed_url.list` | List this pod's public signed URLs |
| GET | `/pods/{pod_id}/datastore/files/tree` | `file.tree` | Get Directory Tree |
| GET | `/pods/{pod_id}/datastore/files/url` | `file.url` | Get a short-lived URL for a file |
| GET | `/pods/{pod_id}/datastore/files/{file_id}` | `file.get_by_id` | Get File by ID |
| GET | `/pods/{pod_id}/datastore/hooks` | `hook.list` | List Hooks |
| GET | `/pods/{pod_id}/datastore/hooks/{name}` | `hook.get` | Get A Hook |
| GET | `/pods/{pod_id}/datastore/public-rows` | `table.public_rows.list` | Tables Open To People Outside |
| GET | `/pods/{pod_id}/datastore/tables` | `table.list` | List Tables |
| GET | `/pods/{pod_id}/datastore/tables/{table_name}` | `table.get` | Get Table |
| GET | `/pods/{pod_id}/datastore/tables/{table_name}/public-rows` | `table.public_rows.get` | Who Outside May Add Rows |
| GET | `/pods/{pod_id}/datastore/tables/{table_name}/records` | `record.list` | List Records |
| GET | `/pods/{pod_id}/datastore/tables/{table_name}/records/{record_id}` | `record.get` | Get Record |
| GET | `/pods/{pod_id}/outcome/history` | `outcome.history` | Where the pod has stood, week by week |
| GET | `/pods/{pod_id}/outcome/standing` | `outcome.standing` | Where the pod stands |
| PATCH | `/pods/{pod_id}/datastore/files/by-path` | `file.update` | Update File |
| PATCH | `/pods/{pod_id}/datastore/hooks/{name}` | `hook.update` | Change A Hook |
| PATCH | `/pods/{pod_id}/datastore/tables/{table_name}` | `table.update` | Update Table |
| PATCH | `/pods/{pod_id}/datastore/tables/{table_name}/columns/{column_name}` | `table.column.update` | Update Column |
| PATCH | `/pods/{pod_id}/datastore/tables/{table_name}/records/{record_id}` | `record.update` | Update Record |
| POST | `/pods/{pod_id}/datastore/files` | `file.upload` | Upload File |
| POST | `/pods/{pod_id}/datastore/files/by-path/retry-processing` | `file.retry_processing` | Retry File Processing |
| POST | `/pods/{pod_id}/datastore/files/folders` | `file.folder.create` | Create Folder |
| POST | `/pods/{pod_id}/datastore/files/search` | `file.search` | Search Files |
| POST | `/pods/{pod_id}/datastore/files/signed-url` | `file.signed_url` | Create a public, hit-capped signed URL for a file |
| POST | `/pods/{pod_id}/datastore/hooks` | `hook.create` | Make A Hook |
| POST | `/pods/{pod_id}/datastore/hooks/{name}/rotate` | `hook.rotate` | Give A Hook A New Secret |
| POST | `/pods/{pod_id}/datastore/query` | `query.execute` | Execute Query |
| POST | `/pods/{pod_id}/datastore/tables` | `table.create` | Create Table |
| POST | `/pods/{pod_id}/datastore/tables/{table_name}/columns` | `table.column.add` | Add Column |
| POST | `/pods/{pod_id}/datastore/tables/{table_name}/records` | `record.create` | Create Record |
| POST | `/pods/{pod_id}/datastore/tables/{table_name}/records/bulk/create` | `record.bulk_create` | Bulk Create |
| POST | `/pods/{pod_id}/datastore/tables/{table_name}/records/bulk/delete` | `record.bulk_delete` | Bulk Delete |
| POST | `/pods/{pod_id}/datastore/tables/{table_name}/records/bulk/update` | `record.bulk_update` | Bulk Update |
| POST | `/pods/{pod_id}/datastore/tables/{table_name}/records/{record_id}/owner` | `record.owner.set` | Hand On or Claim a Record |
| PUT | `/pods/{pod_id}/datastore/files/by-path/markdown` | `file.markdown.attach` | Attach Document Markdown |
| PUT | `/pods/{pod_id}/datastore/tables/{table_name}/access` | `table.access.set` | Set Row Rules |
| PUT | `/pods/{pod_id}/datastore/tables/{table_name}/public-rows` | `table.public_rows.open` | Let People Outside Add Rows |

## decisions

| Method | Path | Operation ID | Summary |
| --- | --- | --- | --- |
| POST | `/pods/{pod_id}/decisions` | `decision.make` | Make a decision |

## function

| Method | Path | Operation ID | Summary |
| --- | --- | --- | --- |
| DELETE | `/pods/{pod_id}/functions/{function_name}` | `function.delete` | Delete Function |
| GET | `/pods/{pod_id}/functions` | `function.list` | List Functions |
| GET | `/pods/{pod_id}/functions/{function_name}` | `function.get` | Get Function |
| GET | `/pods/{pod_id}/functions/{function_name}/permissions` | `function.permissions.get` | Get Function Resource Permissions |
| GET | `/pods/{pod_id}/functions/{function_name}/revisions` | `function.revision.list` | List Function Revisions |
| GET | `/pods/{pod_id}/functions/{function_name}/revisions/{revision_ref}` | `function.revision.get` | Get Function Revision |
| GET | `/pods/{pod_id}/functions/{function_name}/runs` | `function.run.list` | List Runs |
| GET | `/pods/{pod_id}/functions/{function_name}/runs/{run_id}` | `function.run.get` | Get Run |
| PATCH | `/pods/{pod_id}/functions/{function_name}` | `function.update` | Update Function |
| POST | `/pods/{pod_id}/functions` | `function.create` | Create Function |
| POST | `/pods/{pod_id}/functions/{function_name}/revisions/{revision_ref}/promote` | `function.revision.promote` | Promote Function Revision |
| POST | `/pods/{pod_id}/functions/{function_name}/runs` | `function.run` | Execute Function |
| PUT | `/pods/{pod_id}/functions/{function_name}/contacts` | `function.contacts.update` | Open a Function to Contacts |
| PUT | `/pods/{pod_id}/functions/{function_name}/permissions` | `function.permissions.replace` | Replace Function Resource Permissions |

## icon

| Method | Path | Operation ID | Summary |
| --- | --- | --- | --- |
| GET | `/public/icons/{icon_path}` | `icon.public.get` | Get Public Icon |
| POST | `/icons/upload` | `icon.upload` | Upload Icon |

## identity

| Method | Path | Operation ID | Summary |
| --- | --- | --- | --- |
| DELETE | `/organizations/invitations/{invitation_id}` | `org.invitation.revoke` | Revoke Invitation |
| DELETE | `/organizations/{organization_id}/members/{member_id}` | `org.member.remove` | Remove Member |
| DELETE | `/users/me` | `user.current.delete` | Delete Current User |
| GET | `/auth/verify-token` | `auth.verify_token` | Verify access token |
| GET | `/organizations` | `org.list` | List My Organizations |
| GET | `/organizations/invitations` | `org.invitation.list_mine` | List My Invitations |
| GET | `/organizations/invitations/{invitation_id}` | `org.invitation.get` | Get Organization Invitation |
| GET | `/organizations/navigation` | `org.navigation` | List Organizations And Their Pods |
| GET | `/organizations/slug-availability` | `org.slug_availability` | Check Organization Slug Availability |
| GET | `/organizations/suggested` | `org.suggested` | Get Suggested Organizations |
| GET | `/organizations/{organization_id}` | `org.get` | Get Organization |
| GET | `/organizations/{organization_id}/apps` | `org.apps.list` | List Apps Across The Organization |
| GET | `/organizations/{organization_id}/home` | `org.home` | Get Organization Home |
| GET | `/organizations/{organization_id}/home/seen` | `org.home.seen.get` | Get When You Last Looked At Home |
| GET | `/organizations/{organization_id}/invitations` | `org.invitation.list` | List Organization Invitations |
| GET | `/organizations/{organization_id}/members` | `org.member.list` | List Organization Members |
| GET | `/organizations/{organization_id}/needs-you` | `org.needs_you.list` | List What Waits On You Across The Organization |
| GET | `/organizations/{organization_id}/permissions/me` | `org.permissions.me` | My Permissions In An Organization |
| GET | `/organizations/{organization_id}/recents` | `org.recents.get` | Get What Moved Lately In Each Pod |
| GET | `/users/me` | `user.current.get` | Get Current User |
| GET | `/users/me/email-delivery` | `user.email_delivery.get` | Get Email Delivery Status |
| GET | `/users/me/profile` | `user.profile.get` | Get User Profile |
| PATCH | `/organizations/{organization_id}` | `org.update` | Update Organization |
| PATCH | `/organizations/{organization_id}/members/{member_id}/role` | `org.member.update_role` | Update Member Role |
| POST | `/organizations` | `org.create` | Create Organization |
| POST | `/organizations/invitations/{invitation_id}/accept` | `org.invitation.accept` | Accept Invitation |
| POST | `/organizations/{organization_id}/invitations` | `org.invitation.invite` | Invite Member |
| POST | `/organizations/{organization_id}/join` | `org.join_auto_join` | Join Auto-Join Organization |
| POST | `/users/me/email-delivery/test` | `user.email_delivery.test` | Send A Test Email |
| POST | `/users/me/first-workspace` | `users.ensure_first_workspace` | Ensure The Current User Has A Workspace |
| POST | `/users/me/profile` | `user.profile.upsert` | Create or Update Profile |
| PUT | `/organizations/{organization_id}/home/seen` | `org.home.seen.set` | Mark Home Seen |
| PUT | `/users/me/shared-chat-memory` | `users.shared_chat_memory.set` | Set Whether Shared Chats Use Your Memory |
| PUT | `/users/me/work` | `users.work.set` | Say What The Current User Does |

## mcp_access

| Method | Path | Operation ID | Summary |
| --- | --- | --- | --- |
| DELETE | `/oauth/grants/{grant_id}` | `mcp_access.grants.revoke` | Disconnect an MCP client |
| DELETE | `/oauth/grants/{grant_id}/subscriptions/{subscription_id}` | `mcp_access.grants.subscription.delete` | Stop telling a connected app about an event |
| GET | `/oauth/grants` | `mcp_access.grants.list` | MCP clients you have connected |
| GET | `/oauth/mcp-endpoint/{pod_id}` | `mcp_access.endpoint.get` | The MCP URL for a pod |
| POST | `/oauth/grants/{grant_id}/subscriptions/{subscription_id}/resume` | `mcp_access.grants.subscription.resume` | Let a connected app be told about an event again |

## pod

| Method | Path | Operation ID | Summary |
| --- | --- | --- | --- |
| DELETE | `/pods/{pod_id}` | `pod.delete` | Delete Pod |
| DELETE | `/pods/{pod_id}/join-requests/me` | `pod.join_request.withdraw` | Withdraw My Pod Join Request |
| DELETE | `/pods/{pod_id}/members/{pod_member_id}` | `pod.member.remove` | Remove Pod Member |
| DELETE | `/pods/{pod_id}/outcome` | `outcome.clear` | Clear what the pod owns |
| DELETE | `/pods/{pod_id}/resources/{resource_type}/{resource_name}/access/grantees/{grantee_type}/{grantee_id}` | `pod.resource_access.grant.delete` | Delete Resource Access Grant |
| DELETE | `/pods/{pod_id}/roles/{role_name}` | `pod.roles.delete` | Delete Pod Role |
| GET | `/organizations/{organization_id}/pods` | `pod.list` | List Pods by Organization |
| GET | `/organizations/{organization_id}/pods/joinable` | `pod.list_joinable` | List Pods the Caller Can Join |
| GET | `/pods/by-name` | `pod.find_by_name` | Find a Pod by Name |
| GET | `/pods/{pod_id}` | `pod.get` | Get Pod |
| GET | `/pods/{pod_id}/handover/{user_id}` | `pod.member.work` | See What A Person Owns In A Pod |
| GET | `/pods/{pod_id}/join-requests` | `pod.join_request.list` | List Pod Join Requests |
| GET | `/pods/{pod_id}/join-requests/me` | `pod.join_request.me` | Get My Pod Join Request |
| GET | `/pods/{pod_id}/members` | `pod.member.list` | List Pod Members |
| GET | `/pods/{pod_id}/members/lookup/by-email` | `pod.member.lookup_by_email` | Lookup Pod Member By Email |
| GET | `/pods/{pod_id}/members/lookup/by-user-id/{user_id}` | `pod.member.lookup_by_user_id` | Lookup Pod Member By User ID |
| GET | `/pods/{pod_id}/members/{pod_member_id}` | `pod.member.get` | Get Pod Member |
| GET | `/pods/{pod_id}/permissions/catalog` | `pod.permissions.catalog` | Get Pod Permission Catalog |
| GET | `/pods/{pod_id}/permissions/me` | `pod.permissions.me` | Get My Pod Permissions |
| GET | `/pods/{pod_id}/resources/{resource_type}/preview` | `pod.resource.preview` | Preview a Shared Resource |
| GET | `/pods/{pod_id}/resources/{resource_type}/{resource_name}/access` | `pod.resource_access.get` | Get Resource Access |
| GET | `/pods/{pod_id}/roles` | `pod.roles.list` | List Pod Roles |
| GET | `/pods/{pod_id}/roles/{role_name}/permissions` | `pod.role.permissions.get` | Get Pod Role Permissions |
| PATCH | `/pods/{pod_id}` | `pod.update` | Update Pod |
| PATCH | `/pods/{pod_id}/members/{pod_member_id}/roles` | `pod.member.update_roles` | Update Member Roles |
| PATCH | `/pods/{pod_id}/roles/{role_name}` | `pod.roles.update` | Update Pod Role |
| POST | `/pods` | `pod.create` | Create Pod |
| POST | `/pods/{pod_id}/handover` | `pod.member.hand_over` | Hand A Person's Work To Another Member |
| POST | `/pods/{pod_id}/join` | `pod.join` | Join Pod |
| POST | `/pods/{pod_id}/join-requests` | `pod.join_request.create` | Create Pod Join Request |
| POST | `/pods/{pod_id}/join-requests/{join_request_id}/approve` | `pod.join_request.approve` | Approve Pod Join Request |
| POST | `/pods/{pod_id}/join-requests/{join_request_id}/reject` | `pod.join_request.reject` | Reject Pod Join Request |
| POST | `/pods/{pod_id}/members` | `pod.member.add` | Add Pod Member |
| POST | `/pods/{pod_id}/roles` | `pod.roles.create` | Create Pod Role |
| PUT | `/pods/{pod_id}/outcome` | `outcome.set` | Set what the pod owns |
| PUT | `/pods/{pod_id}/resources/{resource_type}/{resource_name}/access/grantees/{grantee_type}/{grantee_id}` | `pod.resource_access.grant.replace` | Replace Resource Access Grant |
| PUT | `/pods/{pod_id}/roles/{role_name}/permissions` | `pod.role.permissions.replace` | Replace Pod Role Permissions |

## pod_bundle

| Method | Path | Operation ID | Summary |
| --- | --- | --- | --- |
| DELETE | `/pods/{pod_id}/bundle/imports/{import_id}` | `pod.bundle.import.cancel` | Cancel Pod Import |
| GET | `/pods/bundle/download` | `pod.bundle.download` | Download A Bundle Archive |
| GET | `/pods/bundle/templates` | `pod.bundle.templates` | Templates to start a Lemma from |
| GET | `/pods/{pod_id}/bundle/exports/{export_id}` | `pod.bundle.export.get` | Get Pod Export Status |
| GET | `/pods/{pod_id}/bundle/imports/{import_id}` | `pod.bundle.import.get` | Get Pod Import Status |
| GET | `/pods/{pod_id}/bundle/imports/{import_id}/events` | `pod.bundle.import.events` | Stream Pod Import Progress |
| GET | `/pods/{pod_id}/bundle/installed` | `pod.bundle.installed.list` | List Installed Bundles |
| GET | `/pods/{pod_id}/bundle/installed/{bundle_key}` | `pod.bundle.installed.get` | Get Installed Bundle |
| GET | `/pods/{pod_id}/bundle/installs/{install_id}` | `pod.bundle.install.get` | Get Plugin Install Status |
| GET | `/pods/{pod_id}/bundle/publishes/{publish_id}` | `pod.bundle.publish.get` | Get Pod Publish Status |
| GET | `/pods/{pod_id}/bundle/publishes/{publish_id}/events` | `pod.bundle.publish.events` | Stream Pod Publish Progress |
| POST | `/pods/start` | `pod.start` | Start a Lemma |
| POST | `/pods/{pod_id}/bundle/exports` | `pod.bundle.export.start` | Start Pod Export |
| POST | `/pods/{pod_id}/bundle/imports` | `pod.bundle.import.start` | Start Pod Import |
| POST | `/pods/{pod_id}/bundle/imports/{import_id}/apply` | `pod.bundle.import.apply` | Apply Pod Import |
| POST | `/pods/{pod_id}/bundle/imports/{import_id}/replan` | `pod.bundle.import.replan` | Re-plan Pod Import |
| POST | `/pods/{pod_id}/bundle/installed/{bundle_key}/claim` | `pod.bundle.installed.parts.claim` | Claim Installed Bundle Parts |
| POST | `/pods/{pod_id}/bundle/installed/{bundle_key}/uninstall` | `pod.bundle.installed.uninstall` | Uninstall Bundle |
| POST | `/pods/{pod_id}/bundle/installs` | `pod.bundle.install.start` | Install Plugins |
| POST | `/pods/{pod_id}/bundle/installs/{install_id}/retry` | `pod.bundle.install.retry` | Retry Failed Plugins |
| POST | `/pods/{pod_id}/bundle/publishes` | `pod.bundle.publish.start` | Publish Pod To GitHub |
| POST | `/pods/{pod_id}/bundle/uploads` | `pod.bundle.upload` | Stage A Local Bundle Upload |
| PUT | `/pods/{pod_id}/bundle/installed/{bundle_key}/parts` | `pod.bundle.installed.parts.record` | Record Installed Bundle Parts |

## schedule

| Method | Path | Operation ID | Summary |
| --- | --- | --- | --- |
| DELETE | `/pods/{pod_id}/schedules/{schedule_name}` | `schedule.delete` | Delete Schedule |
| DELETE | `/pods/{pod_id}/schedules/{schedule_name}/enrolments/me` | `schedule.enrolment.turn_off` | Turn Off For Me |
| GET | `/pods/{pod_id}/events` | `schedule.event.list` | List Events |
| GET | `/pods/{pod_id}/schedules` | `schedule.list` | List Schedules |
| GET | `/pods/{pod_id}/schedules/{schedule_name}` | `schedule.get` | Get Schedule |
| GET | `/pods/{pod_id}/schedules/{schedule_name}/enrolments` | `schedule.enrolment.list` | List Enrolments |
| GET | `/pods/{pod_id}/schedules/{schedule_name}/runs` | `schedule.run.list` | List Schedule Runs |
| GET | `/pods/{pod_id}/schedules/{schedule_name}/skips` | `schedule.skip.list` | List Schedule Skips |
| PATCH | `/pods/{pod_id}/schedules/{schedule_name}` | `schedule.update` | Update Schedule |
| POST | `/pods/{pod_id}/schedules` | `schedule.create` | Create Schedule |
| POST | `/pods/{pod_id}/schedules/{schedule_name}/runs` | `schedule.run.create` | Create Schedule Run |
| POST | `/pods/{pod_id}/schedules/{schedule_name}/runs/{run_id}/retry` | `schedule.run.retry` | Retry Schedule Run |
| PUT | `/pods/{pod_id}/schedules/{schedule_name}/enrolments/me` | `schedule.enrolment.turn_on` | Turn On For Me |

## usage

| Method | Path | Operation ID | Summary |
| --- | --- | --- | --- |
| GET | `/usage/me/events` | `usage.me.events.list` | My Events |
| GET | `/usage/me/limits` | `usage.me.limits.get` | My Limits |
| GET | `/usage/me/stats` | `usage.me.stats.get` | My Stats |
| GET | `/usage/me/summary` | `usage.me.summary.get` | My Summary |
| GET | `/usage/organizations/{organization_id}/contacts-cap` | `usage.organization.contacts_cap.get` | Get Contacts Cap |
| GET | `/usage/organizations/{organization_id}/events` | `usage.organization.events.list` | List Usage Events |
| GET | `/usage/organizations/{organization_id}/limits` | `usage.organization.limits.get` | Get Usage Limits |
| GET | `/usage/organizations/{organization_id}/me` | `usage.organization.me.summary.get` | Get My Usage |
| GET | `/usage/organizations/{organization_id}/stats` | `usage.organization.stats.get` | Get Usage Stats |
| GET | `/usage/organizations/{organization_id}/summary` | `usage.organization.summary.get` | Get Organization Usage Summary |
| PUT | `/usage/organizations/{organization_id}/contacts-cap` | `usage.organization.contacts_cap.update` | Update Contacts Cap |

## web_login

| Method | Path | Operation ID | Summary |
| --- | --- | --- | --- |
| DELETE | `/machines/{ref}/browser/logins/{site}` | `machine.browser.logins.forget` | Sign a machine's browser out of a site |
| DELETE | `/web-logins` | `web_login.delete` | Sign your browser out of a site |
| GET | `/machines/{ref}/browser/logins` | `machine.browser.logins.list` | The sites a machine's browser is signed in to |
| GET | `/web-logins` | `web_login.list` | List the sites your browser is signed in to |
| GET | `/web-logins/sign-ins/{conversation_id}/{tool_call_id}` | `web_login.sign_in.pending` | What a sign-in link is asking for |
| POST | `/web-logins/sign-ins/{conversation_id}/{tool_call_id}/answer` | `web_login.sign_in.answer` | Say whether you signed in |

## workflow

| Method | Path | Operation ID | Summary |
| --- | --- | --- | --- |
| DELETE | `/pods/{pod_id}/workflows/{workflow_name}` | `workflow.delete` | Delete Workflow |
| GET | `/pods/{pod_id}/workflow-runs` | `workflow.run.list_for_pod` | List Workflow Runs In Pod |
| GET | `/pods/{pod_id}/workflow-runs/waiting/assigned-to-me` | `workflow.run.waiting_assigned_to_me` | List Workflow Runs Waiting For Current User |
| GET | `/pods/{pod_id}/workflow-runs/{run_id}` | `workflow.run.get` | Get Workflow Run |
| GET | `/pods/{pod_id}/workflow-runs/{run_id}/stream` | `workflow.run.stream` | Stream Workflow Run |
| GET | `/pods/{pod_id}/workflow-runs/{run_id}/visualize` | `workflow.run.visualize` | Visualize Workflow Run |
| GET | `/pods/{pod_id}/workflows` | `workflow.list` | List Workflows |
| GET | `/pods/{pod_id}/workflows/{workflow_name}` | `workflow.get` | Get Workflow |
| GET | `/pods/{pod_id}/workflows/{workflow_name}/runs` | `workflow.run.list` | List Workflow Runs |
| GET | `/pods/{pod_id}/workflows/{workflow_name}/visualize` | `workflow.visualize` | Visualize Workflow |
| PATCH | `/pods/{pod_id}/workflows/{workflow_name}` | `workflow.update` | Update Workflow Metadata |
| POST | `/pods/{pod_id}/workflow-runs/{run_id}/cancel` | `workflow.run.cancel` | Cancel Workflow Run |
| POST | `/pods/{pod_id}/workflow-runs/{run_id}/form` | `workflow.run.form.submit` | Submit Workflow Run Form |
| POST | `/pods/{pod_id}/workflow-runs/{run_id}/retry` | `workflow.run.retry` | Retry Workflow Run |
| POST | `/pods/{pod_id}/workflows` | `workflow.create` | Create Workflow |
| POST | `/pods/{pod_id}/workflows/{workflow_name}/runs` | `workflow.run.create` | Create Workflow Run |
| PUT | `/pods/{pod_id}/workflows/{workflow_name}/graph` | `workflow.graph.update` | Update Workflow Graph |

## workspace

| Method | Path | Operation ID | Summary |
| --- | --- | --- | --- |
| DELETE | `/machines/{ref}/files` | `machine.files.delete` | Delete a file or directory on a machine |
| DELETE | `/machines/{ref}/previews/{preview_id}` | `machine.preview.revoke` | Revoke a preview; its URL stops answering |
| DELETE | `/machines/{ref}/processes/{process_id}` | `machine.process.kill` | Stop a process |
| DELETE | `/pods/{pod_id}/machines/{name}` | `machine.pod.delete` | Delete a pod machine and its disk |
| GET | `/machine-previews/{label}:open` | `machine.preview.open` | Open a private preview as the signed-in person |
| GET | `/machines` | `machine.list` | List the machines you can see |
| GET | `/machines/{ref}` | `machine.get` | Get one machine |
| GET | `/machines/{ref}/browser` | `machine.browser.status` | Whether a machine's browser can be watched |
| GET | `/machines/{ref}/browser/current-page-url` | `machine.browser.current_page_url` | What page a sign-in's browser is actually showing |
| GET | `/machines/{ref}/files` | `machine.files.list` | List a directory on a machine |
| GET | `/machines/{ref}/files:content` | `machine.files.content` | Read a file on a machine |
| GET | `/machines/{ref}/files:stat` | `machine.files.stat` | Stat one path on a machine |
| GET | `/machines/{ref}/previews` | `machine.preview.list` | A machine's live previews |
| GET | `/machines/{ref}/processes` | `machine.process.list` | What is running on a machine |
| GET | `/machines/{ref}/processes/{process_id}` | `machine.process.get` | One process |
| GET | `/machines/{ref}/processes/{process_id}/output` | `machine.process.output` | A page of a process's output |
| GET | `/machines/{ref}/startup` | `machine.startup` | Whether a machine is ready, without waking it |
| GET | `/machines:policy` | `machine.policy` | Which machines you or a pod may create |
| GET | `/pods/{pod_id}/machines/{name}/grants` | `machine.pod.grants.get` | Which agents and functions are granted a pod machine |
| PATCH | `/pods/{pod_id}/machines/{name}` | `machine.pod.update` | Rename or resize a pod machine |
| POST | `/machines/{ref}/browser:access` | `machine.browser.access` | A signed link to a machine's browser |
| POST | `/machines/{ref}/browser:beacon` | `machine.browser.beacon` | Report how a live screen session went |
| POST | `/machines/{ref}/browser:command` | `machine.browser.command` | Steer a machine's browser from the screen's toolbar |
| POST | `/machines/{ref}/browser:display` | `machine.browser.display` | Set the size of a machine's browser display |
| POST | `/machines/{ref}/browser:navigate` | `machine.browser.navigate` | Open a page in a machine's browser |
| POST | `/machines/{ref}/files:move` | `machine.files.move` | Move or rename a path on a machine |
| POST | `/machines/{ref}/files:sync` | `machine.files.sync` | Copy files between a machine and pod files |
| POST | `/machines/{ref}/previews` | `machine.preview.create` | Open a port on a machine as a preview URL |
| POST | `/machines/{ref}/processes` | `machine.process.start` | Start a process on a machine |
| POST | `/machines/{ref}/processes/{process_id}:input` | `machine.process.input` | Type into a process |
| POST | `/machines/{ref}/processes/{process_id}:resize` | `machine.process.resize` | Resize a process's terminal |
| POST | `/machines/{ref}:release` | `machine.release` | Stop a machine's compute, keeping its disk |
| POST | `/machines/{ref}:reset` | `machine.reset` | Clean a machine by scope |
| POST | `/machines/{ref}:restart` | `machine.restart` | Stop a machine and start it again |
| POST | `/pods/{pod_id}/machines` | `machine.pod.create` | Create a machine the pod's agents share |
| PUT | `/machines/{ref}/files:content` | `machine.files.write` | Write a file on a machine |
| PUT | `/pods/{pod_id}/machines/{name}/grants` | `machine.pod.grants.set` | Replace which agents and functions are granted a pod machine |
