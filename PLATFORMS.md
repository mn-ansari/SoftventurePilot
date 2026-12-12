# Account connections

## Buffer Free

Use one organization and three channels. Connect the SoftVentures Facebook Page, Instagram Business or Creator account and TikTok account through Buffer. Check names and IDs. A personal Instagram profile requires reminders. Do not use a Facebook Group for automatic publishing.

1. Create a developer API key with the minimum permissions for account and channel discovery, post creation, status reads and asset upload. Include assets:write and assets:read for upload and lookup.
2. From the backend, discover organizations and channels. Save the selected organization and stable channel IDs. Read channel type, reminder preference and device availability. Refresh capabilities before dispatch.
3. Send approved file bytes to https://uploads.buffer.com using the documented tus flow. Pass the organization ID and filename. Resume large uploads using the server offset. Save the ready asset ID in that organization.
4. Use Buffer GraphQL createPost once per destination, with channel ID, text, typed asset ID, supported schedulingType and current platform metadata. Use immediate delivery when the local job is due. Never add a second schedule for that job.
5. Inspect mutation result variants even on HTTP 200. Persist provider ID, then reconcile status. A reminder requires the owner to finish publishing on the phone.

For TikTok, present required privacy, interaction and commercial disclosure settings. If the intended format or required setting is unavailable, export the media and caption. Do not assume that a single image can publish automatically. Direct unaudited TikTok posting is private-only.

## LinkedIn

Choose an explicit author type and display name. For personal posting, create a developer app, request Share on LinkedIn and authorize the member with w_member_social. For the business Page, verify organization API access, w_organization_social and the member's Page role. Member authorization alone cannot publish as SoftVentures.

Use the authorization code flow with verified state. Initialize image or video upload for the selected owner, transfer the bytes to the returned URL or URLs, finalize multipart video as required and await processing. Create the post using the returned media URN, selected author URN and current supported LinkedIn version headers. Record the returned post ID. Check read permissions separately.

**Alternative allocation** — If the company Page is essential and direct organization access is unavailable, consider connecting LinkedIn Page through Buffer in place of Facebook. First verify direct Meta Page publishing permissions and perform an approved test. Otherwise keep the original three channels and export LinkedIn manually. Never switch routes on a submitted job.
