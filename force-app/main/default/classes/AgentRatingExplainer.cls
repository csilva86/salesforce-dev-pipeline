/**
 * Agent action that explains the Rating of an account from the revenue bands in
 * Account_Rating_Band__mdt. It only reads, in user mode. An account the running
 * user cannot see is reported as not found; a user without access to a returned
 * field gets the query exception, because hiding it would be misleading.
 */
public with sharing class AgentRatingExplainer {
    /** Bands of the org, read without a query. Tests replace them. */
    @TestVisible
    private static List<Account_Rating_Band__mdt> bands = Account_Rating_Band__mdt.getAll().values();

    /** One explanation asked for by the agent. */
    public class Request {
        /** Account to explain. */
        @InvocableVariable(
            label='Account Id'
            description='Id of the account whose Rating should be explained. When only the name is known, find the account by name first.'
        )
        public Id accountId;
    }

    /** Explanation of one account. */
    public class Response {
        /** Whether the account was found; when false the values are null. */
        @InvocableVariable(
            label='Found'
            description='True when the account exists and the user can see it. When false, only the explanation is filled.'
        )
        public Boolean found = false;

        /** Rating stored on the account; may be null. */
        @InvocableVariable(
            label='Current Rating'
            description='Rating the account has now. Empty when the account has no Rating.'
        )
        public String currentRating;

        /** Annual revenue of the account; may be null. */
        @InvocableVariable(
            label='Annual Revenue'
            description='Annual revenue of the account. Empty when it is not filled in.'
        )
        public Decimal annualRevenue;

        /** Rating of the band the account is in; null when no bands exist. */
        @InvocableVariable(
            label='Expected Rating'
            description='Rating the account should have according to its revenue band. Empty when no bands are configured.'
        )
        public String expectedRating;

        /** Minimum revenue of the band the account is in; null when no bands exist. */
        @InvocableVariable(
            label='Band Minimum Revenue'
            description='Lowest annual revenue of the band that gives the expected Rating. Empty when no bands are configured.'
        )
        public Decimal bandMinimumRevenue;

        /** Whether the two Ratings are equal; null when they cannot be compared. */
        @InvocableVariable(
            label='Matches Rule'
            description='True when the current Rating equals the expected Rating, false when it differs or is blank. Empty when the account was not found or no bands are configured.'
        )
        public Boolean matchesRule;

        /** Outcome in one sentence. */
        @InvocableVariable(
            label='Explanation'
            description='One sentence to tell the user: the revenue, the minimum of the band, the expected and current Rating and whether they match, or that the account was not found.'
        )
        public String explanation;
    }

    /**
     * Explains the Rating of each requested account. All requests share one query.
     * @param requests Accounts to explain
     * @return One response per request, in the same order
     */
    @InvocableMethod(
        label='Explain Account Rating'
        description='Explains why an account has its Rating, or which Rating it should have, by comparing its annual revenue with the configured revenue bands. Use it when the user asks about the Rating of an account and the account Id is known. It changes no data.'
    )
    public static List<Response> explain(List<Request> requests) {
        Set<Id> accountIds = new Set<Id>();
        for (Request req : requests) {
            if (req?.accountId != null) {
                accountIds.add(req.accountId);
            }
        }

        Map<Id, Account> accountsById = readAccounts(accountIds);

        List<Response> responses = new List<Response>();
        for (Request req : requests) {
            responses.add(explainAccount(accountsById.get(req?.accountId)));
        }
        return responses;
    }

    /**
     * Reads the accounts the running user can see.
     * @param accountIds Ids to read; may be empty
     * @return Visible accounts by Id; empty without access to the Account object
     */
    private static Map<Id, Account> readAccounts(Set<Id> accountIds) {
        if (accountIds.isEmpty() || !Schema.sObjectType.Account.isAccessible()) {
            return new Map<Id, Account>();
        }
        return new Map<Id, Account>(
            [
                SELECT Id, Rating, AnnualRevenue
                FROM Account
                WHERE Id IN :accountIds
                WITH USER_MODE
            ]
        );
    }

    /**
     * Compares the Rating of one account with the one its band expects.
     * @param acc Account with Rating and AnnualRevenue; null when it was not found
     * @return The response, always with an explanation
     */
    @TestVisible
    private static Response explainAccount(Account acc) {
        Response res = new Response();
        if (acc == null) {
            res.explanation = 'The account was not found or is not accessible.';
            return res;
        }

        res.found = true;
        res.currentRating = acc.Rating;
        res.annualRevenue = acc.AnnualRevenue;

        Account_Rating_Band__mdt band = findBand(acc.AnnualRevenue);
        if (band == null) {
            res.explanation =
                'The annual revenue of the account is ' + describe(res.annualRevenue) +
                ' and its current Rating is ' + describe(res.currentRating) +
                ', but no rating bands are configured, so the expected Rating cannot be determined.';
            return res;
        }

        res.expectedRating = band.Rating__c;
        res.bandMinimumRevenue = band.Min_Annual_Revenue__c;
        res.matchesRule = res.currentRating == res.expectedRating;
        res.explanation = buildExplanation(res);
        return res;
    }

    /**
     * Finds the band with the highest minimum at or below the revenue. Blank
     * revenue, or revenue below every minimum, belongs to the lowest band.
     * @param revenue Annual revenue; may be null
     * @return The band; null when none is configured
     */
    private static Account_Rating_Band__mdt findBand(Decimal revenue) {
        if (bands.isEmpty()) {
            return null;
        }
        Decimal lowest = lowestMinimum();
        Decimal effectiveRevenue = revenue == null ? lowest : Math.max(revenue, lowest);

        Account_Rating_Band__mdt best;
        for (Account_Rating_Band__mdt band : bands) {
            if (band.Min_Annual_Revenue__c <= effectiveRevenue && (best == null || ranksAbove(band, best))) {
                best = band;
            }
        }
        return best;
    }

    /**
     * Finds the smallest minimum revenue. There must be at least one band.
     * @return Minimum revenue of the lowest band
     */
    private static Decimal lowestMinimum() {
        Decimal lowest = bands[0].Min_Annual_Revenue__c;
        for (Account_Rating_Band__mdt band : bands) {
            lowest = Math.min(lowest, band.Min_Annual_Revenue__c);
        }
        return lowest;
    }

    /**
     * Compares two bands: the higher minimum wins, then the lower sort order.
     * @param candidate Band to test
     * @param current Best band so far
     * @return True when the candidate should replace the current band
     */
    private static Boolean ranksAbove(Account_Rating_Band__mdt candidate, Account_Rating_Band__mdt current) {
        if (candidate.Min_Annual_Revenue__c == current.Min_Annual_Revenue__c) {
            return candidate.Sort_Order__c < current.Sort_Order__c;
        }
        return candidate.Min_Annual_Revenue__c > current.Min_Annual_Revenue__c;
    }

    /**
     * Writes the comparison as one sentence.
     * @param res Response with every other value filled
     * @return The sentence
     */
    private static String buildExplanation(Response res) {
        String placement;
        if (res.annualRevenue == null) {
            placement = 'The annual revenue of the account is blank, so it belongs to the lowest band';
        } else if (res.annualRevenue < res.bandMinimumRevenue) {
            placement =
                'The annual revenue of the account is ' + describe(res.annualRevenue) +
                ', below the minimum of every band, so it belongs to the lowest band';
        } else {
            placement =
                'The annual revenue of the account is ' + describe(res.annualRevenue) +
                ', so it belongs to the band';
        }

        String comparison = res.matchesRule
            ? ', and the current Rating is ' + describe(res.currentRating) + ', which matches.'
            : ', but the current Rating is ' + describe(res.currentRating) + ', which does not match.';

        return placement +
            ' with a minimum of ' + describe(res.bandMinimumRevenue) +
            ' and an expected Rating of ' + res.expectedRating +
            comparison;
    }

    /**
     * Writes an amount in the format of the user, without a currency symbol.
     * @param amount Amount; may be null
     * @return The formatted amount, or "blank"
     */
    private static String describe(Decimal amount) {
        return amount == null ? 'blank' : amount.format();
    }

    /**
     * Writes a Rating.
     * @param rating Rating; may be null
     * @return The Rating, or "blank"
     */
    private static String describe(String rating) {
        return String.isBlank(rating) ? 'blank' : rating;
    }
}
