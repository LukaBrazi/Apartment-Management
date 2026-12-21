"use client";
import {
	useGetSingleIssueQuery,
	useUpdateIssueMutation,
} from "@/lib/redux/features/issues/issueApiSlice";
import React from "react";
import { TIssueUpdateSchema } from "@/lib/validationSchemas";
import { extractErrorMessage } from "@/utils";
import dynamic from "next/dynamic";
import { useRouter } from "next/navigation";
import { Controller, useForm } from "react-hook-form";
import Select from "react-select";
import { toast } from "react-toastify";
import { nextIssueStatuses, statusOptions } from "@/constants";
import customStyles from "../selectStyles";
import { Button } from "@/components/ui/button";
import Spinner from "@/components/shared/Spinner";

const ClientOnly = dynamic<{ children: React.ReactNode }>(
	() => Promise.resolve(({ children }) => <>{children}</>),
	{ ssr: false },
);

interface UpdateParamsProps {
	params: {
		id: string;
	};
}

export default function UpdateIssueForm({ params }: UpdateParamsProps) {
	const issueId = params.id;
	const [updateIssue, { isLoading }] = useUpdateIssueMutation();
	const { data: issueData, isLoading: isIssueLoading } =
		useGetSingleIssueQuery(issueId);
	const router = useRouter();

	// Until the issue is loaded (or if that fails) offer everything: the API
	// has the final say anyway.
	const currentStatus = issueData?.issue.status;
	const allowed = currentStatus ? nextIssueStatuses[currentStatus] : undefined;
	const options = allowed
		? statusOptions.filter((option) => allowed.includes(option.value))
		: statusOptions;
	const isFinal = allowed?.length === 0;

	const {
		handleSubmit,
		control,
		reset,
		formState: { errors },
	} = useForm<TIssueUpdateSchema>();

	const onSubmit = async (formValues: TIssueUpdateSchema) => {
		if (issueId) {
			const valuesWithIssueId = {
				...formValues,
				issueId,
			};

			try {
				await updateIssue(valuesWithIssueId).unwrap();
				toast.success(
					"Заявку оновлено. Мешканець отримає підтвердження електронною поштою",
				);
				reset();
				router.push("/welcome");
			} catch (error) {
				const errorMessage = extractErrorMessage(error);
				toast.error(errorMessage || "An error occurred");
			}
		}
	};
	return (
		<main>
			<form
				noValidate
				onSubmit={handleSubmit(onSubmit)}
				className="flex w-full max-w-md flex-col gap-4 dark:text-black"
			>
				<div>
					<label htmlFor="Status" className="h4-semibold dark:text-babyPowder">
					Статус
				</label>
					<div className="mt-1 flex items-center space-x-3 text-sm">
						<ClientOnly>
							<Controller
								name="status"
								control={control}
								render={({ field: { onChange, onBlur, value } }) => (
									<Select
										className="mt-1 w-full"
										options={options}
										isDisabled={isIssueLoading || isFinal}
										value={statusOptions.find(
											(option) => option.value === value,
										)}
										onChange={(val) => onChange(val?.value)}
										onBlur={onBlur}
										placeholder="Оновити статус заявки"
										instanceId="issue-status-select"
										styles={customStyles}
									/>
								)}
							/>
						</ClientOnly>
					</div>
					{isFinal && (
						<p className="mt-2 text-sm dark:text-babyPowder">
							Заявку закрито, статус уже не змінити.
						</p>
					)}
					{errors.status && (
						<p className="mt-2 text-sm text-red-500">{errors.status.message}</p>
					)}
				</div>

				<Button
					type="submit"
					className="h4-semibold bg-eerieBlack dark:bg-pumpkin mt-2 w-full text-white"
					disabled={isLoading || isIssueLoading || isFinal}
				>
					{isLoading ? <Spinner size="sm" /> : "Оновити статус"}
				</Button>
			</form>
		</main>
	);
}
