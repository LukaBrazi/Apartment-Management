import { allPages } from "../api/allPages";
import { baseApiSlice } from "../api/baseApiSlice";
import {
	AdminCreateUserData,
	AdminEntrance,
	AdminEntranceCreatePayload,
	AdminEntranceGrowPayload,
	AdminEntrancesResponse,
	AdminEntranceUpdatePayload,
	AdminIssueUpdateData,
	AdminIssuesResponse,
	AdminProfilesResponse,
	AdminProfileUpdateData,
	Announcement,
	AnnouncementCreateData,
	AnnouncementsResponse,
	Building,
	BuildingCreateData,
	BuildingUpdateData,
	BuildingsResponse,
	NonTenantResponse,
	Profile,
	ProfileResponse,
	VehiclePass,
	VehiclePassesResponse,
} from "@/types";

export const adminApiSlice = baseApiSlice.injectEndpoints({
	endpoints: (builder) => ({
		// Issues
		getAdminIssues: builder.query<AdminIssuesResponse, void>({
			queryFn: allPages("/issues/", "issues"),
			providesTags: ["Issue"],
		}),
		adminUpdateIssue: builder.mutation<
			{ issue: unknown },
			AdminIssueUpdateData
		>({
			query: ({ issueId, ...body }) => ({
				url: `/issues/admin/update/${issueId}/`,
				method: "PATCH",
				body,
			}),
			invalidatesTags: ["Issue"],
		}),

		// Profiles (admin)
		getAdminAllProfiles: builder.query<AdminProfilesResponse, void>({
			queryFn: allPages("/profiles/admin/all/", "profiles"),
			providesTags: ["User"],
		}),
		adminUpdateProfile: builder.mutation<
			ProfileResponse,
			AdminProfileUpdateData
		>({
			query: ({ slug, ...body }) => ({
				url: `/profiles/admin/${slug}/update/`,
				method: "PATCH",
				body,
			}),
			invalidatesTags: ["User"],
		}),

		// Announcements (admin)
		getAdminAnnouncements: builder.query<AnnouncementsResponse, void>({
			queryFn: allPages("/posts/announcements/admin/"),
			providesTags: ["Announcement"],
		}),
		createAnnouncement: builder.mutation<
			{ announcement: Announcement },
			AnnouncementCreateData
		>({
			query: (body) => ({
				url: "/posts/announcements/admin/",
				method: "POST",
				body,
			}),
			invalidatesTags: ["Announcement"],
		}),
		updateAnnouncement: builder.mutation<
			{ announcement: Announcement },
			{ id: string } & Partial<AnnouncementCreateData>
		>({
			query: ({ id, ...body }) => ({
				url: `/posts/announcements/admin/${id}/`,
				method: "PATCH",
				body,
			}),
			invalidatesTags: ["Announcement"],
		}),
		deleteAnnouncement: builder.mutation<void, string>({
			query: (id) => ({
				url: `/posts/announcements/admin/${id}/`,
				method: "DELETE",
			}),
			invalidatesTags: ["Announcement"],
		}),

		// Passes
		getAdminPasses: builder.query<VehiclePassesResponse, void>({
			queryFn: allPages("/passes/"),
			providesTags: ["VehiclePass"],
		}),
		closePass: builder.mutation<VehiclePass, string>({
			query: (passId) => ({
				url: `/passes/${passId}/close/`,
				method: "POST",
			}),
			invalidatesTags: ["VehiclePass"],
		}),

		// Workers/technicians
		getAdminWorkers: builder.query<NonTenantResponse, void>({
			queryFn: allPages(
				"/profiles/non-tenant-profiles/",
				"non_tenant_profiles",
			),
			providesTags: ["User"],
		}),

		// Admin user creation
		adminCreateUser: builder.mutation<{ profile: Profile }, AdminCreateUserData>({
			query: (data) => ({ url: "/profiles/admin/create-user/", method: "POST", body: data }),
			invalidatesTags: ["User"],
		}),

		// Buildings
		adminGetBuildings: builder.query<BuildingsResponse, void>({
			query: () => "/apartments/buildings/admin/",
			providesTags: ["AdminBuildings"],
		}),
		adminCreateBuilding: builder.mutation<{ building: Building }, BuildingCreateData>({
			query: (data) => ({ url: "/apartments/buildings/create/", method: "POST", body: data }),
			invalidatesTags: ["AdminBuildings", "AdminEntrances", "Apartment"],
		}),
		adminUpdateBuilding: builder.mutation<{ building: Building }, BuildingUpdateData>({
			query: ({ pkid, ...data }) => ({ url: `/apartments/buildings/${pkid}/`, method: "PATCH", body: data }),
			invalidatesTags: ["AdminBuildings", "Apartment"],
		}),
		adminDeleteBuilding: builder.mutation<void, number>({
			query: (pkid) => ({ url: `/apartments/buildings/${pkid}/`, method: "DELETE" }),
			invalidatesTags: ["AdminBuildings", "AdminEntrances", "Apartment"],
		}),

		// ── PR-14: admin entrance CRUD ──────────────────────────────────
		getBuildingEntrances: builder.query<AdminEntrancesResponse, number>({
			query: (buildingPkid) =>
				`/apartments/buildings/${buildingPkid}/entrances/admin/`,
			providesTags: ["AdminEntrances"],
		}),
		adminCreateEntrance: builder.mutation<AdminEntrance, AdminEntranceCreatePayload>({
			query: ({ buildingPkid, ...body }) => ({
				url: `/apartments/buildings/${buildingPkid}/entrances/admin/`,
				method: "POST",
				body,
			}),
			invalidatesTags: ["AdminEntrances", "AdminBuildings", "Apartment"],
		}),
		adminUpdateEntrance: builder.mutation<AdminEntrance, AdminEntranceUpdatePayload>({
			query: ({ id, ...body }) => ({
				url: `/apartments/entrances/${id}/`,
				method: "PATCH",
				body,
			}),
			invalidatesTags: ["AdminEntrances", "AdminBuildings"],
		}),
		adminDeleteEntrance: builder.mutation<void, string>({
			query: (id) => ({
				url: `/apartments/entrances/${id}/`,
				method: "DELETE",
			}),
			invalidatesTags: ["AdminEntrances", "AdminBuildings", "Apartment"],
		}),
		adminGrowEntrance: builder.mutation<AdminEntrance, AdminEntranceGrowPayload>({
			query: ({ id, delta }) => ({
				url: `/apartments/entrances/${id}/grow/`,
				method: "POST",
				body: { delta },
			}),
			invalidatesTags: ["AdminEntrances", "AdminBuildings", "Apartment"],
		}),
	}),
});

export const {
	useGetAdminIssuesQuery,
	useAdminUpdateIssueMutation,
	useGetAdminAllProfilesQuery,
	useAdminUpdateProfileMutation,
	useGetAdminAnnouncementsQuery,
	useCreateAnnouncementMutation,
	useUpdateAnnouncementMutation,
	useDeleteAnnouncementMutation,
	useGetAdminPassesQuery,
	useClosePassMutation,
	useGetAdminWorkersQuery,
	useAdminCreateUserMutation,
	useAdminGetBuildingsQuery,
	useAdminCreateBuildingMutation,
	useAdminUpdateBuildingMutation,
	useAdminDeleteBuildingMutation,
	// PR-14 admin entrances
	useGetBuildingEntrancesQuery,
	useAdminCreateEntranceMutation,
	useAdminUpdateEntranceMutation,
	useAdminDeleteEntranceMutation,
	useAdminGrowEntranceMutation,
} = adminApiSlice;
