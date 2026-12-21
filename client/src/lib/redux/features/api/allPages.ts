import type {
	FetchArgs,
	FetchBaseQueryError,
	FetchBaseQueryMeta,
} from "@reduxjs/toolkit/query";

/** Upper limit of `page_size` on the backend (StandardPagination). */
const MAX_PAGE_SIZE = 100;
/** Requests in flight at once, so a long list does not flood the API. */
const PARALLEL = 4;

interface Page {
	count: number;
	results: { id: string }[];
}

type QueryResult =
	| { data: unknown; error?: undefined; meta?: FetchBaseQueryMeta }
	| { error: FetchBaseQueryError; data?: undefined; meta?: FetchBaseQueryMeta };

type BaseQuery = (args: string | FetchArgs) => QueryResult | PromiseLike<QueryResult>;

type Params = Record<string, string | number | undefined>;

/**
 * `queryFn` that reads a paginated list to the end and returns it in the
 * shape of a single page, so tables can search and sort all rows.
 *
 * `label` is the key GenericJSONRenderer wraps the page in, if any.
 */
export function allPages(url: string, label?: string) {
	return async (
		params: unknown,
		_api: unknown,
		_extra: unknown,
		baseQuery: BaseQuery,
	): Promise<{ data: any } | { error: FetchBaseQueryError }> => {
		const load = async (page: number) => {
			const response = await baseQuery({
				url,
				params: {
					...((params ?? {}) as Params),
					page,
					page_size: MAX_PAGE_SIZE,
				},
			});
			if (response.error) return { error: response.error };
			const body = response.data as any;
			return { page: (label ? body[label] : body) as Page };
		};

		const first = await load(1);
		if (!first.page) return { error: first.error };

		const rows = new Map(first.page.results.map((row) => [row.id, row]));
		const lastPage = Math.ceil(first.page.count / MAX_PAGE_SIZE);

		for (let start = 2; start <= lastPage; start += PARALLEL) {
			const numbers = Array.from(
				{ length: Math.min(PARALLEL, lastPage - start + 1) },
				(_, index) => start + index,
			);
			for (const next of await Promise.all(numbers.map(load))) {
				if (!next.page) {
					// Rows were deleted meanwhile and the last page is gone.
					if (next.error?.status === 404) continue;
					return { error: next.error };
				}
				// A row added meanwhile shifts the pages: keep each row once.
				next.page.results.forEach((row) => rows.set(row.id, row));
			}
		}

		const list = {
			count: rows.size,
			next: null,
			previous: null,
			results: Array.from(rows.values()),
		};
		return { data: label ? { [label]: list } : list };
	};
}
