/**
 * Agent action that creates a follow-up Task on an account for the running
 * user, only after the rep confirmed it. It runs in user mode and changes no
 * other record. A refused or failed request does not affect the others.
 */
public with sharing class AgentCreateFollowupTask {
    private static final Integer MAX_SUBJECT_LENGTH = 255;
    private static final Integer DEFAULT_DUE_DAYS = 3;

    /** Date used for the past-date check and the default due date. Tests replace it. */
    @TestVisible
    private static Date currentDate = Date.today();

    /** One follow-up Task asked for by the agent. */
    public class Request {
        /** Account the Task is linked to. */
        @InvocableVariable(
            label='Account Id'
            description='Id of the account to follow up on. When only the name is known, find the account by name first.'
            required=true
        )
        public Id accountId;

        /** Subject of the Task. */
        @InvocableVariable(
            label='Subject'
            description='Short text saying what the follow-up is about, at most 255 characters.'
            required=true
        )
        public String subject;

        /** Due date; blank means three days from today. */
        @InvocableVariable(
            label='Due Date'
            description='Date the follow-up is due, today or later. Leave it empty to use three days from today.'
        )
        public Date dueDate;

        /** Details of the Task; may be null. */
        @InvocableVariable(
            label='Description'
            description='Optional details or notes for the follow-up.'
        )
        public String description;

        /** Whether the rep confirmed; anything but true creates nothing. */
        @InvocableVariable(
            label='Confirmed'
            description='Whether the rep confirmed the task. The agent must ask the rep before setting it to true: show the account, subject and due date, and wait for a yes. When it is not true, no task is created.'
            required=true
        )
        public Boolean confirmed;
    }

    /** Outcome of one request. */
    public class Response {
        /** Whether the Task was created. */
        @InvocableVariable(
            label='Success'
            description='True when the task was created. When false, the message says why it was not.'
        )
        public Boolean success = false;

        /** Id of the created Task; null when none was created. */
        @InvocableVariable(
            label='Task Id'
            description='Id of the created task. Empty when no task was created.'
        )
        public Id taskId;

        /** Outcome in one sentence. */
        @InvocableVariable(
            label='Message'
            description='One sentence to tell the user: that the task was created, or why it was not.'
        )
        public String message;
    }

    /**
     * Creates one Task per valid request. All requests share one query and one insert.
     * @param requests Tasks to create
     * @return One response per request, in the same order
     */
    @InvocableMethod(
        label='Create Follow-up Task'
        description='Creates a follow-up task on an account, owned by the current user. Use it when the user wants a reminder or follow-up for an account whose Id is known, and only after the user confirmed the details.'
    )
    public static List<Response> create(List<Request> requests) {
        Boolean canCreateTasks = Schema.sObjectType.Task.isCreateable();
        List<Response> responses = new List<Response>();
        Set<Id> accountIds = new Set<Id>();
        for (Request req : requests) {
            Response res = new Response();
            res.message = findProblem(req, canCreateTasks);
            if (res.message == null) {
                accountIds.add(req.accountId);
            }
            responses.add(res);
        }

        Set<Id> readableIds = readAccountIds(accountIds);

        List<Task> tasks = new List<Task>();
        List<Response> pending = new List<Response>();
        for (Integer i = 0; i < requests.size(); i++) {
            Response res = responses[i];
            if (res.message != null) {
                continue;
            }
            if (readableIds.contains(requests[i].accountId)) {
                tasks.add(buildTask(requests[i]));
                pending.add(res);
            } else {
                res.message = 'The account was not found or is not accessible.';
            }
        }

        insertTasks(tasks, pending);
        return responses;
    }

    /**
     * Finds the first reason to refuse a request, without looking at the account.
     * @param req Request to check; may be null
     * @param canCreateTasks Whether the running user may create Tasks
     * @return The message for the user; null when there is no problem
     */
    private static String findProblem(Request req, Boolean canCreateTasks) {
        if (req?.confirmed != true) {
            return 'The task was not created because the rep must confirm first.';
        }
        if (req.accountId == null) {
            return 'The task was not created because the account is required.';
        }
        if (String.isBlank(req.subject)) {
            return 'The task was not created because the subject is required.';
        }
        if (req.subject.length() > MAX_SUBJECT_LENGTH) {
            return 'The task was not created because the subject is longer than ' + MAX_SUBJECT_LENGTH + ' characters.';
        }
        if (req.dueDate != null && req.dueDate < currentDate) {
            return 'The task was not created because the due date is in the past.';
        }
        if (!canCreateTasks) {
            return 'You do not have permission to create tasks.';
        }
        return null;
    }

    /**
     * Finds which accounts the running user can see.
     * @param accountIds Ids to look for; may be empty
     * @return Ids of the visible accounts; empty without access to the Account object
     */
    private static Set<Id> readAccountIds(Set<Id> accountIds) {
        if (accountIds.isEmpty() || !Schema.sObjectType.Account.isAccessible()) {
            return new Set<Id>();
        }
        return new Map<Id, Account>(
            [
                SELECT Id
                FROM Account
                WHERE Id IN :accountIds
                WITH USER_MODE
            ]
        ).keySet();
    }

    /**
     * Builds the Task of a valid request, owned by the running user.
     * @param req Request that passed every check
     * @return The Task, not yet inserted
     */
    private static Task buildTask(Request req) {
        return new Task(
            OwnerId = UserInfo.getUserId(),
            WhatId = req.accountId,
            Subject = req.subject,
            Status = 'Not Started',
            Priority = 'Normal',
            ActivityDate = req.dueDate == null ? currentDate.addDays(DEFAULT_DUE_DAYS) : req.dueDate,
            Description = req.description
        );
    }

    /**
     * Inserts the Tasks with partial success and fills in their responses.
     * @param tasks Tasks to insert; may be empty
     * @param pending Response of each Task, in the same order
     */
    private static void insertTasks(List<Task> tasks, List<Response> pending) {
        if (tasks.isEmpty()) {
            return;
        }
        try {
            List<Database.SaveResult> results = Database.insert(tasks, false, AccessLevel.USER_MODE);
            for (Integer i = 0; i < results.size(); i++) {
                recordResult(results[i], pending[i]);
            }
        } catch (DmlException e) {
            for (Response res : pending) {
                res.message = describeFailure(e.getMessage());
            }
        }
    }

    /**
     * Copies the outcome of one insert to its response.
     * @param result Outcome of the insert
     * @param res Response to fill in
     */
    private static void recordResult(Database.SaveResult result, Response res) {
        if (result.isSuccess()) {
            res.success = true;
            res.taskId = result.getId();
            res.message = 'The follow-up task was created.';
        } else {
            res.message = describeFailure(result.getErrors()[0].getMessage());
        }
    }

    /**
     * Writes the message of a failed insert.
     * @param reason Text Salesforce gave for the failure
     * @return The message for the user
     */
    private static String describeFailure(String reason) {
        return 'The task could not be created: ' + reason;
    }
}
