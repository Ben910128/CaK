/* TERM | maturing principal | 02_Measure.sas | 202611 */
/* maturing principal is calculated before contact suppression. */
proc sql;
 create table work.measure as
 select cust_id,
        sum(principal) as metric,
        count(distinct account_id) as accounts,
        count(*) as observations,
        min(maturity_dt) as first_event format=yymmdd10.,
        max(maturity_dt) as last_event format=yymmdd10.,
        max(principal) as peak,
        min(principal) as trough,
        mean(principal) as typical
 from hist.term_contract
 where maturity_dt between "&asof."d and "&asof."d+30
 and active_flag='Y'
 and currency="&currency."
 and not missing(principal)
 group by cust_id
 having calculated metric >= &floor_amt.
 order by cust_id;
quit;
data work.distribution;
 set work.measure;
 length size_class $16;
 size_class=put(metric,amountband.);
 spread=peak-trough;
 if typical>0 then relative_range=spread/typical;
 else relative_range=.;
 if accounts>0 then per_account=metric/accounts;
 span_days=last_event-first_event+1;
 if observations then density=accounts/observations;
 log_metric=log1p(max(0,metric));
 format metric per_account comma18.2;
 format density percent8.2;
run;
proc univariate data=work.distribution noprint;
 var metric;
 output out=work.percentiles
 pctlpts=5 10 25 50 75 90 95 99
 pctlpre=limit_;
run;
proc means data=work.distribution n mean median p95;
 class size_class;
 var metric accounts spread;
run;

/* Reconcile this step by size_class before downstream selection. */
proc sql;
 create table work.audit_02_measure as
 select size_class,
        count(*) as row_count,
        count(distinct cust_id) as unique_customers,
        sum(missing(metric)) as missing_measure,
        sum(metric) as total_measure,
        min(metric) as low_measure,
        max(metric) as high_measure,
        avg(metric) as avg_measure,
        std(metric) as sd_measure
 from work.distribution
 group by size_class
 order by size_class;
quit;
proc print data=work.audit_02_measure noobs;
 var size_class row_count unique_customers
     missing_measure total_measure
     low_measure high_measure avg_measure sd_measure;
 format total_measure avg_measure comma18.2;
 sum row_count missing_measure;
run;
