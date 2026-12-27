/**
 * Agent action that finds accounts by name. It runs in user mode, so it returns
 * only accounts and fields the running user can see. A user without access to
 * Account or to a returned field gets the query exception: reporting "no account
 * found" instead would be misleading.
 */
public with sharing class AgentAccountSearch {
    private static final Integer MIN_TEXT_LENGTH = 2;
    private static final Integer MAX_RESULTS = 5;

    /**
     * Most rows one call of the action reads, shared by all its requests. Each row
     * is compared with the text of every open request, about 0.5 ms per row with
     * 200 requests, so this keeps a bulk call far from the 10 second CPU limit.
     * Tests lower it.
     */
    @TestVisible
    private static Integer maxQueryRows = 2000;

    /** One search asked for by the agent. */
    public class Request {
        /** Full or partial account name. */
        @InvocableVariable(
            label='Search Text'
            description='Full or partial account name to look for, with at least 2 characters. Use only the name, without words such as account or company that are not part of it.'
        )
        public String searchText;
    }

    /** Result of one search. */
    public class Response {
        /** Matching accounts ordered by name; empty, never null, when there are none. */
        @InvocableVariable(
            label='Accounts'
            description='Up to 5 accounts whose name contains the search text, ordered by name, with Id, name, industry, annual revenue, rating and owner name. Empty when nothing was found.'
        )
        public List<Account> accounts = new List<Account>();

        /** Whether matches beyond the returned ones are known to exist. */
        @InvocableVariable(
            label='Has More Matches'
            description='True when more than 5 accounts match and only the first 5 are returned. When the message says the search was too broad, more accounts may match even if this is false.'
        )
        public Boolean hasMoreMatches = false;

        /** Outcome of the search in plain words. */
        @InvocableVariable(
            label='Message'
            description='Outcome of the search to tell the user: the accounts found with their owners, that none was found, or what to change in the search text.'
        )
        public String message;
    }

    /** Progress of one distinct search text while the query rows are read. */
    private class TextSearch {
        private String text;
        private List<Account> matches = new List<Account>();
        private Boolean hasMore = false;

        private TextSearch(String text) {
            this.text = text;
        }
    }

    /**
     * Finds accounts whose name contains each search text, ignoring case. All
     * requests share one query.
     * @param requests Searches to run
     * @return One response per request, in the same order
     */
    @InvocableMethod(
        label='Find Accounts by Name'
        description='Finds accounts by full or partial name. Use it when the user mentions an account by name, asks to look up an account, or when another action needs an account Id and only the name is known. Returns at most 5 accounts that the user is allowed to see.'
    )
    public static List<Response> search(List<Request> requests) {
        Map<String, TextSearch> searchesByText = new Map<String, TextSearch>();
        Set<String> patterns = new Set<String>();
        for (Request req : requests) {
            String text = normalize(req);
            if (isSearchable(text) && !searchesByText.containsKey(text)) {
                searchesByText.put(text, new TextSearch(text));
                patterns.add(toLikePattern(text));
            }
        }

        Boolean isComplete = patterns.isEmpty() || readMatches(patterns, searchesByText.values());

        List<Response> responses = new List<Response>();
        for (Request req : requests) {
            responses.add(buildResponse(searchesByText.get(normalize(req)), isComplete));
        }
        return responses;
    }

    /**
     * Runs the query and gives each row to every search whose text it contains.
     * @param patterns LIKE patterns of all searches
     * @param searches Searches to fill
     * @return False when the row limit was reached, so matches may be missing
     */
    private static Boolean readMatches(Set<String> patterns, List<TextSearch> searches) {
        Integer rowLimit = Math.min(maxQueryRows, Limits.getLimitQueryRows() - Limits.getQueryRows());
        Integer rowsRead = 0;
        List<TextSearch> openSearches = new List<TextSearch>(searches);

        for (List<Account> page : [
            SELECT Id, Name, Industry, AnnualRevenue, Rating, Owner.Name
            FROM Account
            WHERE Name LIKE :patterns
            WITH USER_MODE
            ORDER BY Name, Id
            LIMIT :rowLimit
        ]) {
            rowsRead += page.size();
            for (Account acc : page) {
                assignToSearches(acc, openSearches);
            }
            if (openSearches.isEmpty()) {
                break;
            }
        }
        return rowsRead < rowLimit;
    }

    /**
     * Adds an account to the searches it matches, and closes a search when one
     * match beyond the maximum shows that there are more.
     * @param acc Account read by the query
     * @param openSearches Searches that still need rows; closed ones are removed
     */
    private static void assignToSearches(Account acc, List<TextSearch> openSearches) {
        String accountName = acc.Name.toLowerCase();
        // Backwards, so that removing an item does not shift the ones still to visit.
        for (Integer i = openSearches.size() - 1; i >= 0; i--) {
            TextSearch current = openSearches[i];
            if (!accountName.contains(current.text)) {
                continue;
            }
            if (current.matches.size() < MAX_RESULTS) {
                current.matches.add(acc);
            } else {
                current.hasMore = true;
                openSearches.remove(i);
            }
        }
    }

    /**
     * Builds the response of one request.
     * @param result Search of the request; null when its text was too short
     * @param isComplete Whether the query read every matching row
     * @return The response, always with a message
     */
    private static Response buildResponse(TextSearch result, Boolean isComplete) {
        Response res = new Response();
        if (result == null) {
            res.message = 'Enter at least ' + MIN_TEXT_LENGTH + ' characters of the account name to search.';
            return res;
        }

        res.accounts = result.matches.clone();
        res.hasMoreMatches = result.hasMore;

        List<String> sentences = new List<String>();
        if (!result.matches.isEmpty()) {
            sentences.add('Accounts found: ' + describe(result.matches) + '.');
        }
        if (result.hasMore) {
            sentences.add(
                'There are more matches; only the first ' + MAX_RESULTS + ' are shown. Use a more specific name to refine the search.'
            );
        } else if (!isComplete) {
            sentences.add(
                'The search was too broad to complete, so accounts may be missing. Use a more specific name.'
            );
        } else if (result.matches.isEmpty()) {
            sentences.add('No account was found with that name.');
        }
        res.message = String.join(sentences, ' ');
        return res;
    }

    /**
     * Lists accounts with their owners, so the owner reaches the agent even when
     * it does not read the relationship field of the record.
     * @param accounts Accounts to list
     * @return Text such as "Acme (owner: Ana Lima); Acme Labs (owner: Rui Reis)"
     */
    private static String describe(List<Account> accounts) {
        List<String> items = new List<String>();
        for (Account acc : accounts) {
            String ownerName = acc.Owner?.Name;
            items.add(ownerName == null ? acc.Name : acc.Name + ' (owner: ' + ownerName + ')');
        }
        return String.join(items, '; ');
    }

    /**
     * Trims and lowercases the text of a request, so equal searches are shared.
     * @param req Request to read; may be null
     * @return The normalized text; empty when there is none
     */
    private static String normalize(Request req) {
        return req?.searchText == null ? '' : req.searchText.trim().toLowerCase();
    }

    /**
     * Checks whether a text is long enough to search for.
     * @param text Normalized text
     * @return True when it has the minimum length
     */
    private static Boolean isSearchable(String text) {
        return text.length() >= MIN_TEXT_LENGTH;
    }

    /**
     * Builds a contains pattern in which the user's %, _ and \ are literal.
     * @param text Normalized text
     * @return Pattern for LIKE
     */
    private static String toLikePattern(String text) {
        // Backslash first: the other replacements add backslashes of their own.
        String escaped = text.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_');
        return '%' + escaped + '%';
    }
}
