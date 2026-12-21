import { rootReducer } from "@/lib/redux/features/rootReducer";
import { configureStore } from "@reduxjs/toolkit";
import { baseApiSlice } from "./features/api/baseApiSlice";

export const makeStore = () => {
	return configureStore({
		reducer: rootReducer,
		middleware: (getDefaultMiddleware) =>
			getDefaultMiddleware().concat(baseApiSlice.middleware),
		devTools: process.env.NODE_ENV !== "production",
	});
};

export type AppStore = ReturnType<typeof makeStore>;
export type RootState = ReturnType<AppStore["getState"]>;
export type AppDispatch = AppStore["dispatch"];
