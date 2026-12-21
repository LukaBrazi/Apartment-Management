"use client";
import { AppStore, makeStore } from "@/lib/redux/store";
import { setupListeners } from "@reduxjs/toolkit/query";
import React, { useEffect, useRef } from "react";
import { Provider } from "react-redux";

interface ProviderProps {
	children: React.ReactNode;
}

export default function ReduxProvider({ children }: ProviderProps) {
	const storeRef = useRef<AppStore>();
	if (!storeRef.current) {
		storeRef.current = makeStore();
	}
	const store = storeRef.current;

	// Refetch on focus / reconnect works only on the store the app renders with.
	useEffect(() => setupListeners(store.dispatch), [store]);

	return <Provider store={store}>{children}</Provider>;
}
