/* SAVER | mean daily balance | 00_Setup.sas | 202611 */
options mprint mlogic symbolgen
        validvarname=v7
        missing='.'
        msglevel=i
        compress=yes;
%let campaign=campaign2;
%let offer=SAVER;
%let month=202611;
%let prior=202610;
%let asof=30NOV2026;
%let outdir=/lab/results/&campaign.;
%let batch=&offer._&month.;
%let min_age=18;
%let max_age=85;
%let threshold=25000;
%let seed=920;
%let sample_rate=0.05;
%let cap=8000;
%let route1=EMAIL;
%let route2=SMS;
%let currency=CNY;
%let control_mod=12;
%let channel=ALL;
%let campaign_label=%str(SAVER, mean daily balance);
%include "/lab/common/libname/retail.sas";
filename rulebook "/lab/common/macros/audience.sas";
%include rulebook;
%include "/lab/common/macros/dynamic.sas";
/* 由调用方在 Session 入口设置 floor_amt，日志只提供部分批次的取值。 */
data work.run_context;
 length campaign $20 product $8
        batch $32 currency $3;
 campaign="&campaign.";
 product="&offer.";
 batch="&batch.";
 currency="&currency.";
 reference="&asof."d;
 prior_end=intnx('month',reference,-1,'end');
 quarter=intck('qtr','01JAN2026'd,reference)+1;
 next_start=intnx('month',reference,1,'b');
 month_start=intnx('month',reference,0,'b');
 days_this_month=day(reference);
 control_fraction=1/&control_mod.;
 format reference prior_end month_start next_start yymmdd10.;
 label reference='Selection cutoff'
       prior_end='Previous closing date';
run;
proc sql;
 create table work.source_catalog as
 select libname,
        memname,
        name,
        type,
        length,
        varnum,
        format
 from dictionary.columns
 where libname='ODS'
 and memname in ("CUSTOMER_&month.","DAILY_BALANCE")
 order by memname,varnum;
quit;
proc contents data=work.run_context varnum;
run;
proc print data=work.source_catalog noobs;
 var memname name varnum type length;
run;
